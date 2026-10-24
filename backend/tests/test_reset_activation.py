"""管理员把学生「重置为待激活」：密码回初始值、旧会话立即失效。

对应线上常见场景：学生激活后忘了密码，且自助激活不能重复执行，
只能由管理员把人退回名单状态，让学生重新走一次激活。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.core.security import encrypt_field, hash_password, mask_id_card
from app.db.session import session_scope
from app.models import Campus, Student

pytestmark = pytest.mark.asyncio

ID_CARD = "320102200801015678"
PASSWORD = "Activated2026"


async def seed_activated(school_id: str, student_no: str, *, activated: bool = True) -> str:
    async with session_scope() as db:
        campus = (
            await db.execute(
                select(Campus)
                .where(Campus.school_id == uuid.UUID(school_id))
                .order_by(Campus.sort_order)
            )
        ).scalars().first()
        assert campus is not None
        student = Student(
            school_id=uuid.UUID(school_id),
            campus_id=campus.id,
            student_no=student_no,
            name="重置测试生",
            gender="男",
            id_card_encrypted=encrypt_field(ID_CARD),
            id_card_mask=mask_id_card(ID_CARD),
            password_hash=hash_password(PASSWORD),
            must_change_password=False,
            activated_at=datetime.now(UTC) if activated else None,
        )
        db.add(student)
        await db.flush()
        return str(student.id)


async def login(client, school_id: str, student_no: str, password: str):
    return await client.post(
        "/api/v1/student/auth/login",
        json={"school_id": school_id, "student_no": student_no, "password": password, "consent": True},
    )


async def test_reset_restores_initial_password(client, admin_headers, demo_school):
    student_id = await seed_activated(demo_school["id"], "2026R0001")
    first = await login(client, demo_school["id"], "2026R0001", PASSWORD)
    assert first.status_code == 200
    old_token = {"Authorization": f"Bearer {first.json()['access_token']}"}

    res = await client.post(
        f"/api/v1/admin/students/{student_id}/reset-activation", headers=admin_headers
    )
    assert res.status_code == 200, res.text
    assert "待激活" in res.json()["message"]

    # 旧令牌因 pv 失配立即失效
    assert (await client.get("/api/v1/student/auth/me", headers=old_token)).status_code == 401

    # 自设密码作废，初始密码恢复（学号后 6 位 + Qm）
    assert (await login(client, demo_school["id"], "2026R0001", PASSWORD)).status_code == 401
    restored = await login(client, demo_school["id"], "2026R0001", "6R0001Qm")
    assert restored.status_code == 200, restored.text
    assert restored.json()["must_change_password"] is True


async def test_reset_marks_account_pending_activation(client, admin_headers, demo_school):
    student_id = await seed_activated(demo_school["id"], "2026R0002")
    await client.post(
        f"/api/v1/admin/students/{student_id}/reset-activation", headers=admin_headers
    )
    async with session_scope() as db:
        row = (await db.execute(select(Student).where(Student.id == uuid.UUID(student_id)))).scalar_one()
        assert row.activated_at is None
        assert row.must_change_password is True

    # 列表接口能看出账号状态，前端据此显示「待激活」
    detail = await client.get(f"/api/v1/admin/students/{student_id}", headers=admin_headers)
    assert detail.status_code == 200
    assert detail.json()["activated_at"] is None


async def test_reset_twice_rejected(client, admin_headers, demo_school):
    student_id = await seed_activated(demo_school["id"], "2026R0003")
    first = await client.post(
        f"/api/v1/admin/students/{student_id}/reset-activation", headers=admin_headers
    )
    assert first.status_code == 200

    second = await client.post(
        f"/api/v1/admin/students/{student_id}/reset-activation", headers=admin_headers
    )
    assert second.status_code == 422
    assert "待激活" in second.json()["message"]


async def test_cross_school_reset_rejected(client, admin_headers):
    """新建一所学校的管理员不能重置启明大学学生的账号。"""
    created = await client.post(
        "/api/v1/admin/schools",
        headers=admin_headers,
        json={
            "name": "外校重置测试大学", "code": "OTHRST", "short_name": "外校",
            "campuses": [{"name": "主校区", "longitude": 118.8, "latitude": 32.06}],
            "init_mode": "blank",
            "admin": {"username": "othrst_admin", "password": "Other@12345", "name": "外校管理员"},
        },
    )
    assert created.status_code == 200, created.text
    login_res = await client.post(
        "/api/v1/admin/auth/login", json={"username": "othrst_admin", "password": "Other@12345"}
    )
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

    async with session_scope() as db:
        target = (
            await db.execute(select(Student).where(Student.student_no == "2026R0003"))
        ).scalars().first()
    assert target is not None

    res = await client.post(
        f"/api/v1/admin/students/{target.id}/reset-activation", headers=headers
    )
    assert res.status_code == 404


async def test_student_token_cannot_reset(client, demo_school):
    student_id = await seed_activated(demo_school["id"], "2026R0004")
    token = await login(client, demo_school["id"], "2026R0004", PASSWORD)
    headers = {"Authorization": f"Bearer {token.json()['access_token']}"}

    res = await client.post(
        f"/api/v1/admin/students/{student_id}/reset-activation", headers=headers
    )
    assert res.status_code == 401
