"""模拟学生数据包自检：学号唯一、身份证合法、院系与宿舍都能对上。

数据由 `datasets/tools/generate_mock_students.py` 生成，这里只做纯文件校验，
不依赖数据库，便于在 CI 上快速发现「改生成器把数据写坏了」。
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "datasets" / "schools"
SCHOOLS = ["qztc", "fjut", "fafu", "fzu", "hqu", "jmu", "xmu"]
WEIGHTS = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
CHECK_CODES = "10X98765432"


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8-sig")
    return [row for row in csv.DictReader(text.splitlines()) if any(v.strip() for v in row.values())]


def id_card_ok(value: str) -> bool:
    if len(value) != 18:
        return False
    if not value[:17].isdigit():
        return False
    total = sum(int(ch) * weight for ch, weight in zip(value[:17], WEIGHTS, strict=False))
    return CHECK_CODES[total % 11] == value[17].upper()


@pytest.mark.parametrize("code", SCHOOLS)
def test_pack_has_hundred_students(code: str) -> None:
    rows = read_csv(ROOT / code / "students.csv")
    assert len(rows) == 100, f"{code} 应有 100 名学生，实际 {len(rows)}"


@pytest.mark.parametrize("code", SCHOOLS)
def test_students_match_org_data(code: str) -> None:
    students = read_csv(ROOT / code / "students.csv")
    depts = read_csv(ROOT / code / "departments.csv")
    dorms = {row["building"] for row in read_csv(ROOT / code / "dorms.csv")}
    pairs = {(row["department"], row["major"]) for row in depts}
    assert pairs, f"{code} 缺少 departments.csv"

    for row in students:
        assert (row["department"], row["major"]) in pairs, f"{code} {row['student_no']} 院系专业不在名单里"
        assert row["dorm_building"] in dorms, f"{code} {row['student_no']} 宿舍楼不存在"


@pytest.mark.parametrize("code", SCHOOLS)
def test_id_card_and_phone_are_valid(code: str) -> None:
    for row in read_csv(ROOT / code / "students.csv"):
        assert id_card_ok(row["id_card"]), f"{code} {row['student_no']} 身份证校验位错误：{row['id_card']}"
        assert len(row["phone"]) == 11 and row["phone"][0] == "1", f"{code} {row['student_no']} 手机号异常"


def test_student_no_is_globally_unique() -> None:
    seen: dict[str, str] = {}
    for code in SCHOOLS:
        for row in read_csv(ROOT / code / "students.csv"):
            no = row["student_no"]
            assert no not in seen, f"学号 {no} 同时出现在 {seen.get(no)} 与 {code}"
            seen[no] = code


def test_existing_qztc_students_are_preserved() -> None:
    """泉州师范学院原有 6 名演示学生不能被生成器覆盖掉。"""
    numbers = {row["student_no"] for row in read_csv(ROOT / "qztc" / "students.csv")}
    for original in ("202601Q001", "202602Q002", "202603Q003"):
        assert original in numbers
