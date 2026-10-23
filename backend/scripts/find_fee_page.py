"""在高校官网定位「收费公示」页面，输出可直接抓取的 URL。

学校官网首页通常不直接挂收费公示，链接藏在「机构设置 → 财务处」里，
或者在招生网。因此分两步：

1. 首页找候选链接（命中 收费/公示/财务/缴费）；
2. 若首页没找到，探测常见子域 cwc / cw / jcc / caiwu / zs，在子站里继续找。

对候选页按「学费 + 住宿费 + 元/生 + 生·年」计数打分，只输出分数最高的。
抓不到就明确说没找到，不猜 URL、不编数字。

用法：
    python scripts/find_fee_page.py
    python scripts/find_fee_page.py --only SDUT,GDUFE
"""

from __future__ import annotations

import argparse
import re
from urllib.parse import urljoin, urlparse

import httpx

UA = "Mozilla/5.0 (compatible; FreshRAG-KB-Builder/1.0)"
TIMEOUT = 15

SCHOOLS = {
    "SDUT": ("山东理工大学", "sdut.edu.cn"),
    "HEBUST": ("河北科技大学", "hebust.edu.cn"),
    "HBUM": ("湖北医药学院", "hbmu.edu.cn"),
    "GDUFE": ("广东财经大学", "gdufe.edu.cn"),
    "SCFAI": ("四川美术学院", "scfai.edu.cn"),
    "IMU": ("内蒙古大学", "imu.edu.cn"),
    "USC": ("南华大学", "usc.edu.cn"),
    "DALU": ("大理大学", "dali.edu.cn"),
}

SUBS = ("cwc", "cw", "jcc", "caiwu", "zs")
LINK_KEYS = re.compile(r"收费|公示|财务|缴费|标准")
SCORE_KEYS = ("学费", "住宿费", "元/生", "元／生", "生·年", "生•年", "元/学年")


def anchors(html: str, base: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for href, raw in re.findall(r'(?is)<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html):
        text = re.sub(r"(?s)<[^>]+>", "", raw).strip()
        if not text or len(text) > 40:
            continue
        url = urljoin(base, href)
        if urlparse(url).scheme in ("http", "https"):
            out.append((url, text))
    return out


def get(client: httpx.Client, url: str) -> str | None:
    try:
        r = client.get(url)
        if r.status_code == 200:
            return r.text
    except httpx.HTTPError:
        pass
    # 少数校级站点证书链不全，兜底一次
    try:
        r = httpx.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT,
                      follow_redirects=True, verify=False)  # noqa: S501
        if r.status_code == 200:
            return r.text
    except httpx.HTTPError:
        pass
    return None


def score(html: str) -> int:
    return sum(html.count(k) for k in SCORE_KEYS)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    only = {c.strip().upper() for c in args.only.split(",") if c.strip()}

    with httpx.Client(timeout=TIMEOUT, headers={"User-Agent": UA},
                      follow_redirects=True) as client:
        for code, (name, domain) in SCHOOLS.items():
            if only and code not in only:
                continue

            root = f"https://www.{domain}"
            candidates: list[tuple[str, str]] = []

            # 第一步：首页找
            html = get(client, root)
            if html:
                candidates += [(u, t) for u, t in anchors(html, root) if LINK_KEYS.search(t)]

            # 第二步：子域探测（首页没结果时才做，省请求）
            subs_html: list[tuple[str, str]] = []
            if not candidates:
                for sub in SUBS:
                    base = f"https://{sub}.{domain}"
                    page = get(client, base)
                    if not page:
                        continue
                    subs_html.append((base, page))
                    # 财务处首页本身可能就是收费公示页
                    candidates.append((base, "财务处首页"))
                    candidates += [
                        (u, t) for u, t in anchors(page, base) if LINK_KEYS.search(t)
                    ]
                    if len(candidates) >= 12:
                        break

            # 第三步：列表页再跟一层文章（各校列表页常有分页，只取前若干条）
            ARTICLE = re.compile(r"/(info|content|art|detail)/")
            extra: list[tuple[str, str]] = []
            for base, page in subs_html[:2]:
                for u, t in anchors(page, base):
                    if ARTICLE.search(u) and u not in {x[0] for x in extra}:
                        extra.append((u, t))
                    if len(extra) >= 10:
                        break

            # 去重后逐个打分
            best: list[tuple[int, str, str]] = []
            seen: set[str] = set()
            for url, text in (candidates + extra)[:25]:
                if url in seen:
                    continue
                seen.add(url)
                html = get(client, url)
                if not html:
                    continue
                s = score(html)
                if s >= 3:
                    best.append((s, url, text))

            best.sort(reverse=True)
            if best:
                s, url, text = best[0]
                print(f"{code:7} 分数={s:3d}  {text[:18]}  ->  {url}")
            else:
                print(f"{code:7} 未找到（候选 {len(candidates)} 个）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
