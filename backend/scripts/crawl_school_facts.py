"""从学校官网抓取公开的收费、报到、联系方式信息，生成知识库草稿。

设计原则（比抓得多更重要）：
1. **不猜**：抓不到就写 `<<待确认>>`，绝不用模型补数字；
2. **可追溯**：每条产出都带 source_url + fetched_at，方便人工核对；
3. **克制**：单域名 1 秒 1 请求，遵守 robots.txt 的 Disallow；
4. **正交**：只抽「学费/住宿费/元每生每年/报到/迎新/电话/地址」这几类行，
   不整页搬运，避免把导航、版权声明一起塞进知识库。

用法：
    python scripts/crawl_school_facts.py --config ../datasets/crawl/targets.json
    python scripts/crawl_school_facts.py --config ... --only UJS --dry-run

配置格式见 datasets/crawl/targets.json。
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import re
import time
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path

import httpx

UA = "FreshRAG-KB-Builder/1.0 (+contact: school-admin)"
TIMEOUT = 15
DELAY = 1.0

FEE_KEYS = ("学费", "住宿费", "收费", "元/生", "元／生", "代收")
REPORT_KEYS = ("报到", "迎新", "入学须知", "注册")
CONTACT_KEYS = ("咨询电话", "联系电话", "招生办", "地址", "邮编")

MIN_LEN = 12
MAX_LEN = 300


def html_to_text(raw: str) -> str:
    """去脚本/样式，剥标签，保留段落换行。不依赖 bs4，避免新增依赖。"""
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
        if any(k in line for k in keys):
            if line not in hits:
                hits.append(line)
    return hits[:40]


def robots_allows(base: str, path: str) -> bool:
    """best-effort：robots 拉不到就当允许，抓到 Disallow 就老实跳过。"""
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
    # 官网编码常见 gbk，交给 httpx 的 charset 推断，失败再兜底
    if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
        resp.encoding = resp.charset_encoding or "utf-8"
    return resp.text


async def crawl_school(item: dict, out_root: Path, dry_run: bool) -> dict:
    code = item["code"]
    name = item["name"]
    pages: list[dict] = item.get("pages", [])
    result = {"code": code, "name": name, "fetched": 0, "fee": 0, "report": 0, "contact": 0}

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
            report = pick_lines(text, REPORT_KEYS)
            contact = pick_lines(text, CONTACT_KEYS)
            blocks.append((page.get("title", url), url, fee, report, contact))
            result["fetched"] += 1
            result["fee"] += len(fee)
            result["report"] += len(report)
            result["contact"] += len(contact)
            await asyncio.sleep(DELAY)

    if dry_run or not blocks:
        return result

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"# {name} · 收费与报到信息（自动抓取草稿）",
        "",
        f"> 抓取时间：{now}",
        "> 采集方式：学校官网公开页面自动抽取，**未经人工核对**",
        "> confidence：collected（待复核）",
        "",
        "## 学费与收费",
        "",
    ]
    fee_any = False
    for title, url, fee, _, _ in blocks:
        if fee:
            fee_any = True
            lines.append(f"### 来源：{title}")
            lines.append(f"<{url}>")
            lines.extend(f"- {ln}" for ln in fee)
            lines.append("")
    if not fee_any:
        lines.append("<<待确认：本次抓取未获得学费/住宿费条目，请查看财务处公示附件>>")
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
    for title, url, _, _, contact in blocks:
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

    print(f"{'学校':<14}{'页面':>4}{'收费行':>7}{'报到行':>7}{'联系行':>7}  说明")
    for r in rows:
        note = r.get("written", "")
        if r.get("errors"):
            note = (note + " " if note else "") + f"错误{len(r['errors'])}个"
        if r.get("skipped"):
            note += " 跳过robots"
        print(
            f"{r['name'][:12]:<14}{r['fetched']:>4}{r['fee']:>7}"
            f"{r['report']:>7}{r['contact']:>7}  {note}"
        )

    if args.dry_run:
        print("\n（dry-run，未写文件）")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
