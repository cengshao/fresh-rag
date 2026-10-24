"""为现有学校批量生成模拟新生数据包。

用法：
    python datasets/tools/generate_mock_students.py                 # 默认每校 100 人
    python datasets/tools/generate_mock_students.py --per-school 30
    python datasets/tools/generate_mock_students.py --only FJUT,XMU

产出（写入 datasets/schools/<code>/）：
- departments.csv / dorms.csv / flow.json：仅当目录里没有时才生成，已有配置不会被覆盖
- students.csv：每校补足到 N 人，已存在的学号会跳过

所有姓名、手机号、身份证均为构造数据，不对应任何真实个人；
身份证按 GB 11643 计算校验位，仅用于让「后 6 位激活」流程可验证。
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "datasets" / "schools"

SCHOOLS = [
    {
        "code": "QZTC", "name": "泉州师范学院", "kind": "师范",
        "area": "350500", "prefix": "202610", "start": 7,
    },
    {
        "code": "FJUT", "name": "福建理工大学", "kind": "理工",
        "area": "350100", "prefix": "202611", "start": 1,
    },
    {
        "code": "FAFU", "name": "福建农林大学", "kind": "农林",
        "area": "350100", "prefix": "202612", "start": 1,
    },
    {
        "code": "FZU", "name": "福州大学", "kind": "理工",
        "area": "350100", "prefix": "202613", "start": 1,
    },
    {
        "code": "HQU", "name": "华侨大学", "kind": "综合",
        "area": "350500", "prefix": "202614", "start": 1,
    },
    {
        "code": "JMU", "name": "集美大学", "kind": "综合",
        "area": "350200", "prefix": "202615", "start": 1,
    },
    {
        "code": "XMU", "name": "厦门大学", "kind": "综合",
        "area": "350200", "prefix": "202616", "start": 1,
    },
]

DEPT_TEMPLATES: dict[str, dict[str, list[str]]] = {
    "理工": {
        "计算机与信息工程学院": ["计算机科学与技术", "软件工程", "人工智能"],
        "机械与能源工程学院": ["机械设计制造及其自动化", "车辆工程", "能源与动力工程"],
        "土木工程学院": ["土木工程", "工程管理", "给排水科学与工程"],
        "电子信息学院": ["电子信息工程", "通信工程", "自动化"],
        "经济管理学院": ["工商管理", "会计学", "国际经济与贸易"],
    },
    "农林": {
        "农学院": ["农学", "植物保护", "种子科学与工程"],
        "林学院": ["林学", "森林保护", "园林"],
        "园艺学院": ["园艺", "设施农业科学与工程"],
        "动物科学学院": ["动物科学", "动物医学"],
        "食品科学学院": ["食品科学与工程", "食品质量与安全"],
    },
    "综合": {
        "文学院": ["汉语言文学", "汉语国际教育", "秘书学"],
        "经济学院": ["经济学", "金融学", "统计学"],
        "管理学院": ["工商管理", "市场营销", "物流管理"],
        "化学化工学院": ["化学", "应用化学", "化学工程与工艺"],
        "外国语学院": ["英语", "日语", "翻译"],
    },
    "师范": {
        "文学与传播学院": ["汉语言文学", "广播电视学"],
        "数学与计算机科学学院": ["数学与应用数学", "计算机科学与技术"],
        "外国语学院": ["英语", "商务英语"],
        "教育科学学院": ["小学教育", "学前教育"],
        "音乐与舞蹈学院": ["音乐学", "舞蹈学"],
        "美术与设计学院": ["美术学", "视觉传达设计"],
    },
}

DORM_TEMPLATE = [
    ("1 号学生公寓", "D1", "男", 6, 6, 4),
    ("2 号学生公寓", "D2", "男", 6, 6, 4),
    ("3 号学生公寓", "D3", "女", 6, 6, 4),
    ("4 号学生公寓", "D4", "女", 6, 6, 4),
    ("5 号学生公寓", "D5", "不限", 5, 8, 4),
]

FLOW_NODES = [
    {
        "code": "info", "name": "信息确认", "order_no": 1, "node_type": "form",
        "description": "核对姓名、身份证号、联系方式与紧急联系人", "icon": "user",
        "estimated_minutes": 3,
        "form_fields": [
            {"key": "name", "label": "姓名", "type": "text", "required": True},
            {"key": "phone", "label": "本人手机号", "type": "phone", "required": True},
            {"key": "emergency_contact", "label": "紧急联系人", "type": "text", "required": True},
            {"key": "emergency_phone", "label": "紧急联系人电话", "type": "phone", "required": True},
        ],
        "depends_on": [],
    },
    {
        "code": "material", "name": "材料上传", "order_no": 2, "node_type": "material",
        "description": "上传录取通知书、身份证正反面等材料，等待辅导员审核", "icon": "camera",
        "estimated_minutes": 5, "need_verify": True, "verifier_role": "counselor",
        "required_materials": [
            {"key": "admission", "label": "录取通知书", "accept": "image", "max_count": 2, "required": True},
            {"key": "id_card", "label": "身份证正反面", "accept": "image", "max_count": 2, "required": True},
        ],
        "depends_on": ["info"],
    },
    {
        "code": "dorm", "name": "宿舍确认", "order_no": 3, "node_type": "form",
        "description": "确认宿舍楼栋、房间号与床位，登记到校时间", "icon": "home",
        "estimated_minutes": 2,
        "form_fields": [
            {"key": "room_no", "label": "房间号", "type": "text", "required": False},
            {"key": "arrival_time", "label": "预计到校时间", "type": "text", "required": False},
        ],
        "depends_on": ["info"],
    },
    {
        "code": "payment", "name": "费用缴纳", "order_no": 4, "node_type": "payment",
        "description": "登记学费与住宿费缴纳情况，支持现场缴费与绿色通道", "icon": "credit-card",
        "estimated_minutes": 3,
        "config": {"pay_channel": "offline"},
        "depends_on": ["dorm"],
    },
    {
        "code": "verify", "name": "现场核验", "order_no": 5, "node_type": "verify",
        "description": "到校后在接待点出示电子报到单，核验身份并领取校园卡", "icon": "shield",
        "estimated_minutes": 10, "need_verify": True, "verifier_role": "counselor",
        "depends_on": ["material", "payment"],
    },
    {
        "code": "finish", "name": "报到完成", "order_no": 6, "node_type": "notice",
        "description": "全部环节已完成，可前往宿舍入住", "icon": "check",
        "estimated_minutes": 1, "is_required": False, "depends_on": ["verify"],
    },
]

SURNAMES = [
    "王", "李", "张", "刘", "陈", "杨", "赵", "黄", "周", "吴",
    "徐", "孙", "胡", "朱", "高", "林", "何", "郭", "马", "罗",
    "梁", "宋", "郑", "谢", "韩", "唐", "冯", "于", "董", "萧",
    "程", "曹", "袁", "邓", "许", "傅", "沈", "曾", "彭", "吕",
]
MALE_NAMES = [
    "浩然", "宇轩", "嘉懿", "思远", "承泽", "子墨", "明轩", "文博", "俊熙", "泽宇",
    "一鸣", "皓轩", "睿哲", "天佑", "志远", "星河", "书言", "亦辰", "沐阳", "柏舟",
]
FEMALE_NAMES = [
    "雨桐", "若曦", "语嫣", "思琪", "欣怡", "梦瑶", "静姝", "知微", "书瑶", "亦菲",
    "清越", "未晞", "念安", "抒桐", "晚晴", "若初", "以南", "亦柔", "望舒", "星野",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8-sig")
    return [row for row in csv.DictReader(text.splitlines()) if any(v.strip() for v in row.values())]


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(rows)


def build_departments(kind: str) -> list[list[str]]:
    template = DEPT_TEMPLATES.get(kind, DEPT_TEMPLATES["综合"])
    rows: list[list[str]] = []
    for dept, majors in template.items():
        for major in majors:
            rows.append([dept, major, "本科", "4"])
    return rows


def ensure_config(code_dir: Path, school: dict) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """已有配置优先复用；没有才按学校类型生成，避免覆盖学校自己的数据。"""
    dept_path = code_dir / "departments.csv"
    dorm_path = code_dir / "dorms.csv"
    flow_path = code_dir / "flow.json"

    if not read_csv(dept_path):
        write_csv(dept_path, ["department", "major", "level", "duration"], build_departments(school["kind"]))
        print(f"  + departments.csv（{school['kind']}模板）")
    if not read_csv(dorm_path):
        write_csv(
            dorm_path,
            ["building", "code", "gender", "floors", "rooms_per_floor", "beds_per_room"],
            [[b, c, g, str(f), str(r), str(bed)] for b, c, g, f, r, bed in DORM_TEMPLATE],
        )
        print("  + dorms.csv")
    if not flow_path.exists() or not json.loads(flow_path.read_text(encoding="utf-8")).get("nodes"):
        flow_path.write_text(
            json.dumps(
                {
                    "name": "新生报到流程",
                    "code": "freshman",
                    "version": 1,
                    "description": "信息确认 → 材料上传 → 宿舍确认 → 缴费确认 → 现场核销 → 完成",
                    "nodes": FLOW_NODES,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print("  + flow.json（6 环节）")

    return read_csv(dept_path), read_csv(dorm_path)


def id_card(area: str, birth: date, seq: int) -> str:
    base = f"{area}{birth:%Y%m%d}{seq:03d}"
    weights = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    codes = "10X98765432"
    total = sum(int(ch) * w for ch, w in zip(base, weights))
    return base + codes[total % 11]


def phone(rng: random.Random) -> str:
    # 11 位：1 + 网段位 + 9 位尾号
    return f"1{rng.choice('3456789')}{rng.randint(100_000_000, 999_999_999)}"


def pick_dorm(dorms: list[dict[str, str]], gender: str, rng: random.Random) -> str:
    candidates = [d["building"] for d in dorms if d.get("gender") in (gender, "不限")]
    return rng.choice(candidates) if candidates else ""


def build_students(
    school: dict, depts: list[dict[str, str]], dorms: list[dict[str, str]],
    per_school: int, rng: random.Random, existing_nos: set[str],
) -> list[list[str]]:
    majors = [(d["department"], d["major"]) for d in depts if d.get("major")]
    if not majors:
        return []

    rows: list[list[str]] = []
    seq = school["start"]
    guard = 0
    while len(rows) < per_school and guard < per_school * 20:
        guard += 1
        student_no = f"{school['prefix']}{seq:04d}"
        seq += 1
        if student_no in existing_nos:
            continue

        gender = rng.choice(["男", "女"])
        pool = MALE_NAMES if gender == "男" else FEMALE_NAMES
        name = rng.choice(SURNAMES) + rng.choice(pool)
        dept, major = majors[len(rows) % len(majors)]
        birth = date(2007, 1, 1) + timedelta(days=rng.randint(0, 700))
        rows.append([
            student_no,
            name,
            gender,
            dept,
            major,
            f"{major}{rng.randint(1, 3)} 班",
            phone(rng),
            pick_dorm(dorms, gender, rng),
            id_card(school["area"], birth, rng.randint(1, 999)),
        ])
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="生成模拟新生数据包")
    parser.add_argument("--per-school", type=int, default=100, help="每校学生总数（含已有）")
    parser.add_argument("--only", default="", help="只处理指定学校代码，逗号分隔")
    parser.add_argument("--seed", type=int, default=20261024, help="随机种子，固定后结果可复现")
    args = parser.parse_args()

    wanted = {c.strip().upper() for c in args.only.split(",") if c.strip()} or None
    total = 0
    for school in SCHOOLS:
        if wanted and school["code"] not in wanted:
            continue
        code_dir = OUT / school["code"].lower()
        code_dir.mkdir(parents=True, exist_ok=True)
        rng = random.Random(f"{args.seed}-{school['code']}")

        print(f"{school['code']} {school['name']}")
        depts, dorms = ensure_config(code_dir, school)

        student_path = code_dir / "students.csv"
        existing = read_csv(student_path)
        # 早期名单没有身份证列；补齐后才能走「身份证后 6 位」激活
        for row in existing:
            if not (row.get("id_card") or "").strip():
                birth = date(2007, 1, 1) + timedelta(days=rng.randint(0, 700))
                row["id_card"] = id_card(school["area"], birth, rng.randint(1, 999))
        existing_nos = {row.get("student_no", "").strip() for row in existing}
        need = max(args.per_school - len([r for r in existing if r.get("student_no")]), 0)

        fresh = build_students(school, depts, dorms, need, rng, existing_nos)
        header = ["student_no", "name", "gender", "department", "major", "class_name", "phone", "dorm_building", "id_card"]
        write_csv(
            student_path,
            header,
            [[row.get(key, "") for key in header] for row in existing] + fresh,
        )
        total += len(existing) + len(fresh)
        print(f"  students.csv：已有 {len(existing)} 人，新增 {len(fresh)} 人")

    print(f"完成：共 {total} 名学生")


if __name__ == "__main__":
    main()
