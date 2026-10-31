"""数据包导入：幂等、续跑与隔离。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.db.session import session_scope
from app.models import (
    DormBed,
    Faq,
    MapPoint,
    School,
    Student,
    User,
)
from app.services.school_import import import_pack
from app.services.school_pack import load_pack

pytestmark = pytest.mark.asyncio

CODE = "IMPT"


def _build_pack(tmp_path: Path) -> Path:
    folder = tmp_path / CODE.lower()
    folder.mkdir(parents=True)

    meta = {
        "name": "导入测试学院", "code": CODE, "short_name": "导入",
        "city": "测试市", "province": "测试省", "address": "测试路 9 号",
        "report_start": "2026-09-05", "report_end": "2026-09-07",
        "campuses": [{"name": "主校区", "address": "测试路 9 号",
                      "longitude": 118.6, "latitude": 24.8}],
    }
    (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    (folder / "departments.csv").write_text(
        "department,major,level,duration\n"
        "计算机学院,软件工程,本科,4\n"
        "计算机学院,计算机科学与技术,本科,4\n",
        encoding="utf-8",
    )
    (folder / "dorms.csv").write_text(
        "building,code,gender,floors,rooms_per_floor,beds_per_room\n"
        "1 号公寓,D1,男,2,2,2\n",
        encoding="utf-8",
    )
    (folder / "flow.json").write_text(json.dumps({
        "name": "测试流程", "code": "freshman-test", "nodes": [
            {"code": "info", "name": "信息确认", "order_no": 1, "node_type": "form"},
            {"code": "material", "name": "材料上传", "order_no": 2,
             "node_type": "material", "depends_on": ["info"]},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    (folder / "map.json").write_text(json.dumps({
        "points": [
            {"name": "东门", "category": "gate", "longitude": 118.6005, "latitude": 24.8005},
            {"name": "报到大厅", "category": "service", "longitude": 118.6010, "latitude": 24.8010},
        ],
        "routes": [
            {"name": "东门 → 报到大厅", "from_point": "东门", "to_point": "报到大厅"},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    (folder / "faqs.csv").write_text(
        "question,answer,category,keywords,is_hot\n"
        "报到要带什么？,带录取通知书与身份证,报到,材料,1\n",
        encoding="utf-8",
    )
    (folder / "students.csv").write_text(
        "student_no,name,gender,department,major,class_name,phone,dorm_building\n"
        "2026909001,陈知遥,男,计算机学院,软件工程,软件2601,13800009001,1 号公寓\n"
        "2026909002,林未晞,女,计算机学院,计算机科学与技术,计科2601,13800009002,1 号公寓\n",
        encoding="utf-8",
    )
    (folder / "guide.md").write_text("# 导入测试学院报到指南\n\n请携带录取通知书。\n", encoding="utf-8")
    return folder


async def _import(root: Path) -> dict:
    pack = load_pack(root)
    async with session_scope() as db:
        operator = (
            await db.execute(select(User).where(User.username == "admin"))
        ).scalar_one()
        result = await import_pack(db, pack, operator=operator)
    return result.model_dump()


async def _counts() -> dict[str, int]:
    async with session_scope() as db:
        school = (
            await db.execute(select(School).where(School.code == CODE))
        ).scalar_one()
        async def count(model, *cond):
            stmt = select(func.count()).select_from(model)
            for c in cond:
                stmt = stmt.where(c)
            return int((await db.execute(stmt)).scalar_one())
        return {
            "students": await count(Student, Student.school_id == school.id),
            "faqs": await count(Faq, Faq.school_id == school.id),
            "points": await count(MapPoint, MapPoint.school_id == school.id),
            "dorms_beds": await count(DormBed, DormBed.school_id == school.id),
        }


async def test_import_creates_everything(tmp_path: Path, prepared_db):
    result = await _import(_build_pack(tmp_path))
    assert result["status"] == "created", result
    sections = result["sections"]
    assert sections["departments"]["created"] >= 2
    assert sections["dorms"]["created"] == 1
    assert sections["flow"]["created"] == 1
    assert sections["map"]["created"] >= 2
    assert sections["faqs"]["created"] == 1
    assert sections["guide"]["created"] == 1
    assert sections["students"]["created"] == 2


async def test_import_is_idempotent(tmp_path: Path, prepared_db):
    root = _build_pack(tmp_path)
    await _import(root)
    before = await _counts()

    second = await _import(root)
    after = await _counts()

    assert second["status"] == "skipped"
    assert after["students"] == before["students"]
    assert after["faqs"] == before["faqs"]
    assert after["points"] == before["points"]
    assert after["dorms_beds"] == before["dorms_beds"]
    assert second["sections"]["departments"]["created"] == 0


async def test_resume_after_partial_loss(tmp_path: Path, prepared_db):
    """手工删除 FAQ 后重跑，只补 FAQ，不重复其他段。"""
    root = _build_pack(tmp_path)
    await _import(root)

    async with session_scope() as db:
        school = (await db.execute(select(School).where(School.code == CODE))).scalar_one()
        rows = (await db.execute(select(Faq).where(Faq.school_id == school.id))).scalars().all()
        for row in rows:
            await db.delete(row)

    before = await _counts()
    assert before["faqs"] == 0

    third = await _import(root)
    after = await _counts()
    assert after["faqs"] == 1
    assert third["sections"]["faqs"]["created"] == 1
    assert third["sections"]["students"]["created"] == 0
    assert after["students"] == before["students"]


async def test_students_belong_to_correct_school(tmp_path: Path, prepared_db):
    root = _build_pack(tmp_path)
    await _import(root)
    async with session_scope() as db:
        school = (await db.execute(select(School).where(School.code == CODE))).scalar_one()
        students = (
            await db.execute(select(Student).where(Student.school_id == school.id))
        ).scalars().all()
        assert len(students) == 2
        assert all(s.student_no.startswith("2026909") for s in students)
        # 密码规则：学号后 6 位 + Qm
        from app.core.security import verify_password

        assert verify_password("909001Qm", students[0].password_hash)
