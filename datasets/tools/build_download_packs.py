"""把「下载」目录里的公众号推文整理成标准学校数据包。

用法：python datasets/tools/build_download_packs.py

只生成 meta.json + guide.md：
- 报到时间、校区名从正文提取（confidence=collected）；
- 院系专业、宿舍、流程推文里没有，留给学校在管理端补（不编造）；
- 坐标是城市级近似值（confidence=constructed），上线前需学校核对。
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[2]
DOWNLOAD = WORKSPACE / "下载"
OUT = WORKSPACE / "datasets" / "schools"

SCHOOLS = [
    {
        "code": "FJUT", "dir": "福建理工大学", "name": "福建理工大学", "short": "闽工院",
        "city": "福州", "type": "理工", "website": "https://www.fjut.edu.cn",
        "lng": 119.204, "lat": 26.062,
        "address": "福建省福州市闽侯县上街镇（旗山校区）",
    },
    {
        "code": "FAFU", "dir": "福建农林大学", "name": "福建农林大学", "short": "闽农林",
        "city": "福州", "type": "农林", "website": "https://www.fafu.edu.cn",
        "lng": 119.245, "lat": 26.087,
        "address": "福建省福州市仓山区上下店路（金山校区）",
    },
    {
        "code": "FZU", "dir": "福州大学", "name": "福州大学", "short": "福大",
        "city": "福州", "type": "理工", "website": "https://www.fzu.edu.cn",
        "lng": 119.196, "lat": 26.058,
        "address": "福建省福州市闽侯县上街镇学园路（旗山校区）",
    },
    {
        "code": "HQU", "dir": "华侨大学", "name": "华侨大学", "short": "华大",
        "city": "泉州", "type": "综合", "website": "https://www.hqu.edu.cn",
        "lng": 118.641, "lat": 24.918,
        "address": "福建省泉州市丰泽区城华北路（泉州校区）",
    },
    {
        "code": "JMU", "dir": "集美大学", "name": "集美大学", "short": "集大",
        "city": "厦门", "type": "综合", "website": "https://www.jmu.edu.cn",
        "lng": 118.097, "lat": 24.568,
        "address": "福建省厦门市集美区银江路",
    },
    {
        "code": "XMU", "dir": "厦门大学", "name": "厦门大学", "short": "厦大",
        "city": "厦门", "type": "综合", "website": "https://www.xmu.edu.cn",
        "lng": 118.096, "lat": 24.438,
        "address": "福建省厦门市思明区思明南路（思明校区）",
    },
]

DATE_RE = re.compile(
    r"(\d{1,2})\s*月\s*(\d{1,2})\s*日"
    r"(?:\s*[-—~～至到]\s*(?:(\d{1,2})\s*月\s*)?(\d{1,2})\s*日)?"
)
CAMPUS_RE = re.compile(r"([\u4e00-\u9fa5]{2,4}校区)")
NOISE_LINES = {"在小说阅读器读本章", "去阅读", "微信扫一扫关注该公众号"}
NOISE_CAMPUS = (
    "各校区", "该校区", "本校区", "新校区", "老校区", "校区内", "校区外",
    # 推文里常见的动词短语被正则吞进来，直接丢弃（校区由学校在管理端补）
    "报到", "时间", "进入", "前往", "分别", "统一", "接送", "车辆", "以下", "上述",
    "及", "停至", "为主", "按照", "位于", "直达", "查阅", "这份", "双校区", "三个",
)


def clean_markdown(text: str) -> str:
    out: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("!["):
            continue
        if line in NOISE_LINES or line.startswith("_2026年"):
            continue
        if re.fullmatch(r"[_*\s\-—–|]+", line):
            continue
        out.append(line)
    return "\n".join(out)


def find_report_window(text: str) -> tuple[date | None, date | None]:
    for match in DATE_RE.finditer(text):
        month = int(match.group(1))
        day = int(match.group(2))
        if not 1 <= month <= 12 or not 1 <= day <= 31:
            continue
        start = date(2026, month, day)
        end = start
        if match.group(4):
            end_month = int(match.group(3)) if match.group(3) else month
            end_day = int(match.group(4))
            if 1 <= end_month <= 12 and 1 <= end_day <= 31:
                end = date(2026, end_month, end_day)
        if end < start:
            end = start
        return start, end
    return None, None


def find_campuses(text: str, city: str) -> list[str]:
    seen: list[str] = []
    # 先剥掉「福州仓山校区」里的城市前缀，否则 4 字主体会被长度规则误杀
    cleaned = text
    if city:
        cleaned = re.sub(
            rf"{re.escape(city)}(?=[\u4e00-\u9fa5]{{2,3}}校区)", "", cleaned
        )
    for match in CAMPUS_RE.finditer(cleaned):
        name = match.group(1)
        if any(bad in name for bad in NOISE_CAMPUS):
            continue
        # 校区名主体只可能是 2-3 字（鼓山/铜盘/大学城/思明），多出来的都是动词短语
        core = name[:-2]
        if not 2 <= len(core) <= 3:
            continue
        # 「福州仓山校区」去掉城市前缀；「泉州校区」本身就以城市命名，需保留
        bare = f"{city}校区"
        if name.startswith(city) and name != bare and len(name) > len(bare):
            name = name[len(city):]
        if name in seen:
            continue
        seen.append(name)
        if len(seen) >= 3:
            break
    return seen


def build_pack(school: dict) -> tuple[dict, str] | None:
    source_dir = DOWNLOAD / school["dir"]
    if not source_dir.exists():
        print(f"跳过 {school['name']}：目录不存在")
        return None

    parts: list[str] = []
    for md in sorted(source_dir.glob("*.md")):
        parts.append(clean_markdown(md.read_text(encoding="utf-8")))
    body = "\n\n".join(part for part in parts if part)
    if len(body) < 300:
        print(f"跳过 {school['name']}：正文过短（{len(body)} 字）")
        return None

    start, end = find_report_window(body)
    campus_names = find_campuses(body, school["city"]) or ["主校区"]

    campuses = []
    for index, name in enumerate(campus_names):
        # 只有主校区用给定坐标，其余按 0.01° 偏移占位，避免所有校区叠在一点
        campuses.append(
            {
                "name": name if name.endswith("校区") else f"{name}校区",
                "code": f"C{index + 1}",
                "address": school["address"] if index == 0 else f"{school['city']}（{name}，地址待确认）",
                "longitude": round(school["lng"] + 0.012 * index, 6),
                "latitude": round(school["lat"] + 0.008 * index, 6),
                "zoom": 15,
            }
        )

    type_label = "综合类" if school["type"] == "综合" else f"{school['type']}类"
    intro = f"{school['name']}位于福建省{school['city']}市，是一所{type_label}普通高等学校。"

    meta = {
        "name": school["name"],
        "code": school["code"],
        "short_name": school["short"],
        "city": school["city"],
        "province": "福建",
        "school_type": school["type"],
        "website": school["website"],
        "address": school["address"],
        "intro": intro,
        "theme_color": "#1E5EFF",
        "hotline": "",
        "report_start": start.isoformat() if start else None,
        "report_end": end.isoformat() if end else None,
        "template_key": "comprehensive",
        "admin": {
            "username": f"{school['code'].lower()}_admin",
            "name": f"{school['name']}迎新管理员",
            "phone": "",
        },
        "campuses": campuses,
        "confidence": {
            "name": "collected",
            "code": "collected",
            "website": "collected",
            "address": "constructed",
            "report_start": "collected" if start else "pending",
            "report_end": "collected" if end else "pending",
            "campuses[0].longitude": "constructed",
            "campuses[0].latitude": "constructed",
            "departments": "pending",
            "dorms": "pending",
            "flow": "pending",
        },
        "sources": {
            "official_site": school["website"],
            "note": "报到时间与校区名从学校官方推文提取；坐标为城市级近似值，地址仅到区/镇，需学校核对",
        },
    }

    guide = (
        f"# {school['name']} 2026 级新生报到指南\n\n"
        f"> 来源：学校官方公众号推文（本地整理），仅作演示与检索语料；"
        f"正式上线前请以学校最新通知为准。\n\n{body}\n"
    )
    return meta, guide


def main() -> None:
    built = 0
    for school in SCHOOLS:
        result = build_pack(school)
        if result is None:
            continue
        meta, guide = result
        target = OUT / meta["code"].lower()
        target.mkdir(parents=True, exist_ok=True)
        (target / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (target / "guide.md").write_text(guide, encoding="utf-8")
        built += 1
        print(
            f"生成 {meta['code']:<5}{meta['name']:<10} "
            f"校区 {len(meta['campuses'])} 个，"
            f"报到 {meta['report_start'] or '待确认'} ~ {meta['report_end'] or '待确认'}，"
            f"正文 {len(guide)} 字"
        )
    print(f"完成：{built} 所学校")


if __name__ == "__main__":
    main()
