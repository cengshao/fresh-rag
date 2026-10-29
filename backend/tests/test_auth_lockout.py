"""管理员失败计数必须真实落库，达到阈值后锁定账号。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def test_admin_login_locks_after_repeated_failures(
    client, platform_headers, demo_school
):
    username = "lock_probe_admin"
    created = await client.post(
        f"/api/v1/admin/schools/{demo_school['id']}/admins",
        headers=platform_headers,
        json={"username": username, "password": "Lock@12345", "name": "锁定测试"},
    )
    assert created.status_code in (200, 201), created.text

    for _ in range(10):
        res = await client.post(
            "/api/v1/admin/auth/login",
            json={"username": username, "password": "Wrong@12345"},
        )
        assert res.status_code == 401, res.text

    # 第 11 次即使密码正确，也应因锁定被拒绝
    res = await client.post(
        "/api/v1/admin/auth/login",
        json={"username": username, "password": "Lock@12345"},
    )
    assert res.status_code == 401, res.text
    assert "锁定" in res.json()["message"]

@pytest.mark.asyncio
async def test_student_login_locks_after_repeated_failures(client, demo_school):
    import uuid

    from sqlalchemy import select

    from app.core.security import hash_password
    from app.db.session import session_scope
    from app.models import Campus, Student

    student_no = "2026LOCK001"
    async with session_scope() as db:
        campus = (
            await db.execute(
                select(Campus).where(Campus.school_id == uuid.UUID(demo_school["id"]))
            )
        ).scalars().first()
        db.add(
            Student(
                school_id=uuid.UUID(demo_school["id"]),
                campus_id=campus.id if campus else None,
                student_no=student_no,
                name="锁定测试生",
                gender="男",
                password_hash=hash_password("Lock@12345"),
                must_change_password=False,
                is_active=True,
            )
        )

    for _ in range(10):
        res = await client.post(
            "/api/v1/student/auth/login",
            json={
                "school_id": demo_school["id"],
                "student_no": student_no,
                "password": "Wrong@12345",
                "consent": True,
            },
        )
        assert res.status_code == 401, res.text

    res = await client.post(
        "/api/v1/student/auth/login",
        json={
            "school_id": demo_school["id"],
            "student_no": student_no,
            "password": "Lock@12345",
            "consent": True,
        },
    )
    assert res.status_code == 401, res.text
    assert "锁定" in res.json()["message"]
