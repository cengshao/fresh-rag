"""从学校官网抓取公开的收费、报到、联系方式信息，生成知识库草稿。

为什么要解析附件：各校「收费标准」几乎都以 xlsx / pdf / docx 附件形式挂在财务处
列表页上，只抓 HTML 正文只能拿到标题（实测山东理工、广东财经、内蒙古大学三所，
正文金额命中 0 条）。因此本脚本除了抓页面，还会跟进页面里的附件并解析表格。

设计原则（比抓得多更重要）：
1. **不猜**：抓不到就写 `<<待确认>>`，绝不用模型补数字；
2. **可追溯**：每条产出带 source_url + fetched_at，附件标注「附件」；
3. **克制**：单域名 1 秒 1 请求，遵守 robots.txt；附件限 15MB、每校最多 4 个；
4. **正交**：只抽「学费/住宿费/元每生每年/报到/电话/地址」这类行。

用法：
    python scripts/crawl_school_facts.py --config ../datasets/crawl/targets.json
    python scripts/crawl_school_facts.py --config ... --only SDUT --dry-run

配置格式见 datasets/crawl/targets.json。
"""

from __future__ import annotations

import argparse
import asyncio
import html
import io
import json
import re
import time
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import httpx

UA = "FreshRAG-KB-Builder/1.0 (+contact: school-admin)"
TIMEOUT = 20
DELAY = 1.0
MAX_ATTACH = 4
MAX_BYTES = 15 * 1024 * 1024

FEE_KEYS = ("学费", "住宿费", "收费", "元/生", "元／生", "代收")
REPORT_KEYS = ("报到", "迎新", "入学须知", "注册")
CONTACT_KEYS = ("咨询电话", "联系电话", "招生办", "地址", "邮编")
ATTACH_RE = re.compile(r"\.(xlsx?|docx?|pdf)(\?|$)", re.I)

MIN_LEN = 8
MAX_LEN = 300


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>", "\n", raw)
    raw = re.sub(r"(?i)</(p|div|tr|li|h[1-6])>", "\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    text = html.unescape(raw)
    lines = [re.sub(r"[ \t\u3000]+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def pick_lines(text: str, keys: tuple[str, ...]) -> list[str]:
    hits: list[str] = []
    for line in text.splitlines():
        if not (MIN_LEN <= len(line) <= MAX_LEN):
            continue
        if any(k in line for k in keys) and line not in hits:
            hits.append(line)
    return hits[:40]


def parse_xlsx(blob: bytes) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    out: list[str] = []
    for ws in wb.worksheets[:4]:
        for row in ws.iter_rows(values_only=True):
            cells = [str(c).strip() for c in row if c not in (None, "")]
            if cells:
                out.append(" | ".join(cells))
    wb.close()
    return "\n".join(out)


def parse_docx(blob: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(blob))
    out = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables[:6]:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                out.append(" | ".join(cells))
    return "\n".join(out)


def parse_pdf(blob: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(blob))
    out: list[str] = []
    for page in reader.pages[:20]:
        try:
            out.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - 加密/损坏页跳过
            continue
    return "\n".join(out)


def parse_attachment(url: str, blob: bytes) -> str:
    low = url.lower()
    try:
        if "xls" in low:
            return parse_xlsx(blob)
        if "doc" in low:
            return parse_docx(blob)
        if low.endswith(".pdf") or ".pdf" in low:
            return parse_pdf(blob)
    except Exception:  # noqa: BLE001 - 附件格式千奇百怪，失败即跳过
        return ""
    return ""


def robots_allows(base: str, path: str) -> bool:
    try:
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(base.rstrip("/") + "/robots.txt")
        with httpx.Client(timeout=8, headers={"User-Agent": UA}) as c:
            resp = c.get(rp.url)
        if resp.status_code != 200:
            return True
        rp.parse(resp.text.splitlines())
        return rp.can_fetch(UA, base.rstrip("/") + path)
    except Exception:  # noqa: BLE001
        return True


async def fetch(client: httpx.AsyncClient, url: str) -> str:
    resp = await client.get(url)
    resp.raise_for_status()
    if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
        resp.encoding = resp.charset_encoding or "utf-8"
    return resp.text


def find_attachments(html_text: str, base: str) -> list[str]:
    out: list[str] = []
    for href in re.findall(r'(?i)href=["\']([^"\']+)["\']', html_text):
        if ATTACH_RE.search(href):
            url = urljoin(base, href)
            if url not in out:
                out.append(url)
    return out[:MAX_ATTACH]


ARTICLE_RE = re.compile(r"/(info|content|art|detail|article)/", re.I)
ARTICLE_HINT = re.compile(r"收费|标准|学费|缴费|公示|2026|2025")


def article_links(html_text: str, base: str, host: str) -> list[str]:
    """列表页里的文章链接，优先带年份或收费字样的。"""
    picked: list[str] = []
    for href, raw in re.findall(
        r'(?is)<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html_text
    ):
        url = urljoin(base, href)
        if httpx.URL(url).host != host or not ARTICLE_RE.search(url):
            continue
        text = re.sub(r"(?s)<[^>]+>", "", raw).strip()
        if ARTICLE_HINT.search(text) or re.search(r"20\d{2}", text):
            if url not in picked:
                picked.append(url)
        if len(picked) >= 5:
            break
    return picked


async def crawl_school(item: dict, out_root: Path, dry_run: bool) -> dict:
    code = item["code"]
    name = item["name"]
    pages: list[dict] = item.get("pages", [])
    result = {"code": code, "name": name, "fetched": 0, "fee": 0,
              "report": 0, "contact": 0, "attach": 0}

    blocks: list[tuple[str, str, list[str], list[str], list[str]]] = []
    async with httpx.AsyncClient(
        timeout=TIMEOUT, headers={"User-Agent": UA}, follow_redirects=True
    ) as client:
        for page in pages:
            url = page["url"]
            parsed = httpx.URL(url)
            if not robots_allows(f"{parsed.scheme}://{parsed.host}", parsed.path or "/"):
                result.setdefault("skipped", []).append(f"{url} (robots)")
                continue
            try:
                raw = await fetch(client, url)
            except Exception as exc:  # noqa: BLE001
                result.setdefault("errors", []).append(f"{url}: {str(exc)[:80]}")
                continue

            text = html_to_text(raw)
            fee = pick_lines(text, FEE_KEYS)

            # 附件：收费表通常只在这里面
            async def harvest(html_text: str, page_url: str) -> None:
                for attach in find_attachments(html_text, page_url):
                    try:
                        resp = await client.get(attach)
                        if resp.status_code != 200 or len(resp.content) > MAX_BYTES:
                            continue
                        body = parse_attachment(attach, resp.content)
                    except Exception:  # noqa: BLE001
                        continue
                    if not body:
                        continue
                    rows = pick_lines(body, ("学费", "住宿费", "元", "生·年", "专业"))
                    if rows:
                        fee.extend(f"{r}（附件）" for r in rows)
                        result["attach"] += 1
                    await asyncio.sleep(DELAY)

            await harvest(raw, url)

            # 列表页往往只有标题，真正的表格在文章页里，再跟一层
            if result["attach"] == 0:
                for art in article_links(raw, url, parsed.host)[:3]:
                    try:
                        araw = await fetch(client, art)
                    except Exception:  # noqa: BLE001
                        continue
                    fee.extend(pick_lines(html_to_text(araw), FEE_KEYS))
                    await harvest(araw, art)
                    await asyncio.sleep(DELAY)

            blocks.append(
                (page.get("title", url), url, fee,
                 pick_lines(text, REPORT_KEYS), pick_lines(text, CONTACT_KEYS))
            )
            result["fetched"] += 1
            result["fee"] += len(fee)
            result["report"] += len(blocks[-1][3])
            result["contact"] += len(blocks[-1][4])
            await asyncio.sleep(DELAY)

    if dry_run or not blocks:
        return result

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"# {name} · 收费与报到信息（自动抓取草稿）",
        "",
        f"> 抓取时间：{now}",
        "> 采集方式：学校官网公开页面与附件自动抽取，**未经人工核对**",
        "> confidence：collected（待复核）",
        "",
        "## 学费与收费",
        "",
    ]
    fee_any = False
    amount_found = False
    for title, url, fee, _, _ in blocks:
        if fee:
            fee_any = True
            if any(re.search(r"\d+\s*元|元\s*[/／]\s*生", ln) for ln in fee):
                amount_found = True
            lines.append(f"### 来源：{title}")
            lines.append(f"<{url}>")
            lines.extend(f"- {ln}" for ln in fee)
            lines.append("")
    if not fee_any:
        lines.append("<<待确认：本次抓取未获得学费/住宿费条目，请查看财务处公示附件>>")
        lines.append("")
    elif not amount_found:
        lines.append("<<待确认：该页面只说明缴费流程，未出现具体金额，需另找收费标准公示>>")
        lines.append("")

    lines += ["## 报到与迎新", ""]
    rep_any = False
    for title, url, _, report, _ in blocks:
        if report:
            rep_any = True
            lines.append(f"### 来源：{title}")
            lines.append(f"<{url}>")
            lines.extend(f"- {ln}" for ln in report)
            lines.append("")
    if not rep_any:
        lines.append("<<待确认：报到日期与流程通常只发在公众号长图或录取通知书，官网未抓取到>>")
        lines.append("")

    lines += ["## 联系方式", ""]
    con_any = False
    for _t, _u, _f, _r, contact in blocks:
        if contact:
            con_any = True
            lines.extend(f"- {ln}" for ln in contact)
    if not con_any:
        lines.append("<<待确认>>")
    lines.append("")

    out_dir = out_root / code.lower()
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "01-收费与报到.md"
    out_file.write_text("\n".join(lines), encoding="utf-8")
    result["written"] = str(out_file)
    return result


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="../datasets/crawl/targets.json")
    parser.add_argument("--out", default="../datasets/kb")
    parser.add_argument("--only", default="", help="只跑指定学校代码，逗号分隔")
    parser.add_argument("--dry-run", action="store_true", help="只统计命中行数，不写文件")
    args = parser.parse_args()

    cfg_path = Path(args.config)
    if not cfg_path.exists():
        print(f"配置不存在：{cfg_path}")
        return 2

    config = json.loads(cfg_path.read_text(encoding="utf-8"))
    only = {c.strip().upper() for c in args.only.split(",") if c.strip()}
    out_root = Path(args.out)

    rows = []
    for item in config.get("schools", []):
        if only and item["code"].upper() not in only:
            continue
        rows.append(await crawl_school(item, out_root, args.dry_run))

    print(f"{'学校':<14}{'页面':>4}{'附件':>5}{'收费行':>7}{'报到行':>7}{'联系行':>7}  说明")
    for r in rows:
        note = r.get("written", "")
        if r.get("errors"):
            note = (note + " " if note else "") + f"错误{len(r['errors'])}个"
        if r.get("skipped"):
            note += " 跳过robots"
        print(
            f"{r['name'][:12]:<14}{r['fetched']:>4}{r['attach']:>5}{r['fee']:>7}"
            f"{r['report']:>7}{r['contact']:>7}  {note}"
        )

    if args.dry_run:
        print("\n（dry-run，未写文件）")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
