"""新生账号激活：只允许名单里的学生认领，身份证后 6 位是唯一凭证。

回归背景：历史实现只有登录，初始密码「学号后 6 位 + Qm」是公开规则，
知道学号就能登录。激活机制让学生自己设置密码，并把「名单 + 身份证」作为准入。
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core import limiter
from app.core.config import settings
from app.core.security import encrypt_field, hash_password, mask_id_card
from app.db.session import session_scope
from app.models import Campus, Student

pytestmark = pytest.mark.asyncio

ID_CARD = "320102200801011234"


async def seed_student(
    school_id: str, student_no: str, *, name: str = "测试新生", with_id_card: bool = True
) -> None:
    """往演示学校插一个「名单里但未激活」的学生。"""
    async with session_scope() as db:
        exists = (
            await db.execute(
                select(Student.id).where(
                    Student.school_id == uuid.UUID(school_id), Student.student_no == student_no
                )
            )
        ).scalar_one_or_none()
        if exists is not None:
            return
        campus = (
            await db.execute(
                select(Campus)
                .where(Campus.school_id == uuid.UUID(school_id))
                .order_by(Campus.sort_order)
            )
        ).scalars().first()
        assert campus is not None
        db.add(
            Student(
                school_id=uuid.UUID(school_id),
                campus_id=campus.id,
                student_no=student_no,
                name=name,
                gender="女",
                id_card_encrypted=encrypt_field(ID_CARD) if with_id_card else "",
                id_card_mask=mask_id_card(ID_CARD) if with_id_card else "",
                password_hash=hash_password(student_no[-6:] + "Qm"),
            )
        )
        await db.flush()


def payload(school_id: str, student_no: str, **overrides) -> dict:
    body = {
        "school_id": school_id,
        "student_no": student_no,
        "name": "测试新生",
        "id_card_last6": "011234",
        "password": "NewPass2026",
        "consent": True,
        "consent_version": "",
    }
    body.update(overrides)
    return body


async def test_activate_success(client, demo_school):
    limiter._memory_hits.clear()
    await seed_student(demo_school["id"], "2026T0001")

    res = await client.post(
        "/api/v1/student/auth/activate", json=payload(demo_school["id"], "2026T0001")
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["access_token"]
    assert body["must_change_password"] is False
    assert body["school_id"] == demo_school["id"]

    # 新密码立即可用，且不再是初始密码
    login = await client.post(
        "/api/v1/student/auth/login",
        json={
            "school_id": demo_school["id"], "student_no": "2026T0001",
            "password": "NewPass2026", "consent": True,
        },
    )
    assert login.status_code == 200, login.text
    # 初始密码（学号后 6 位 + Qm）必须已失效
    initial = "2026T0001"[-6:] + "Qm"
    old = await client.post(
        "/api/v1/student/auth/login",
        json={
            "school_id": demo_school["id"], "student_no": "2026T0001",
            "password": initial, "consent": True,
        },
    )
    assert old.status_code == 401


async def test_wrong_name_rejected(client, demo_school):
    limiter._memory_hits.clear()
    await seed_student(demo_school["id"], "2026T0002")
    res = await client.post(
        "/api/v1/student/auth/activate",
        json=payload(demo_school["id"], "2026T0002", name="李四"),
    )
    assert res.status_code == 422
    assert "姓名或身份证" in res.json()["message"]


async def test_wrong_id_card_rejected(client, demo_school):
    limiter._memory_hits.clear()
    await seed_student(demo_school["id"], "2026T0003")
    res = await client.post(
        "/api/v1/student/auth/activate",
        json=payload(demo_school["id"], "2026T0003", id_card_last6="999999"),
    )
    assert res.status_code == 422


async def test_unknown_student_rejected(client, demo_school):
    limiter._memory_hits.clear()
    res = await client.post(
        "/api/v1/student/auth/activate", json=payload(demo_school["id"], "NOT-IN-LIST")
    )
    assert res.status_code == 422
    assert "名单" in res.json()["message"]


async def test_duplicate_activation_rejected(client, demo_school):
    limiter._memory_hits.clear()
    await seed_student(demo_school["id"], "2026T0004")
    first = await client.post(
        "/api/v1/student/auth/activate", json=payload(demo_school["id"], "2026T0004")
    )
    assert first.status_code == 200

    second = await client.post(
        "/api/v1/student/auth/activate",
        json=payload(demo_school["id"], "2026T0004", password="Another2026"),
    )
    assert second.status_code == 409


async def test_weak_password_rejected(client, demo_school):
    limiter._memory_hits.clear()
    await seed_student(demo_school["id"], "2026T0005")
    res = await client.post(
        "/api/v1/student/auth/activate",
        json=payload(demo_school["id"], "2026T0005", password="12345678"),
    )
    assert res.status_code == 422


async def test_missing_id_card_in_list(client, demo_school):
    limiter._memory_hits.clear()
    await seed_student(demo_school["id"], "2026T0006", with_id_card=False)
    res = await client.post(
        "/api/v1/student/auth/activate", json=payload(demo_school["id"], "2026T0006")
    )
    assert res.status_code == 422
    assert "身份证" in res.json()["message"]


async def test_consent_required(client, demo_school):
    limiter._memory_hits.clear()
    await seed_student(demo_school["id"], "2026T0007")
    res = await client.post(
        "/api/v1/student/auth/activate",
        json=payload(demo_school["id"], "2026T0007", consent=False),
    )
    assert res.status_code == 400
    assert res.json()["code"] == "CONSENT_REQUIRED"


async def test_activate_is_rate_limited(client, demo_school):
    limiter._memory_hits.clear()
    await seed_student(demo_school["id"], "2026T0008")
    body = payload(demo_school["id"], "2026T0008", id_card_last6="999999")

    statuses = []
    for _ in range(settings.ACTIVATE_RATE_LIMIT_PER_MINUTE + 1):
        res = await client.post("/api/v1/student/auth/activate", json=body)
        statuses.append(res.status_code)
    limiter._memory_hits.clear()

    assert statuses[-1] == 429
    assert all(code in (422, 429) for code in statuses)


async def test_login_blocked_before_activation_when_required(client, demo_school, monkeypatch):
    limiter._memory_hits.clear()
    await seed_student(demo_school["id"], "2026T0010")
    monkeypatch.setattr(settings, "STUDENT_REQUIRE_ACTIVATION", True)

    res = await client.post(
        "/api/v1/student/auth/login",
        json={
            "school_id": demo_school["id"], "student_no": "2026T0010",
            "password": "2026T0010"[-6:] + "Qm", "consent": True,
        },
    )
    assert res.status_code == 401
    assert "尚未激活" in res.json()["message"]
