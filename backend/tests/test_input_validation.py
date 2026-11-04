"""登录入参校验与管理端作用域隔离。

- 账号首尾空白自动清理，账号中间出现空白直接 422，避免「明明密码对却登不进」
- 全空白密码视为误触，返回 422 而不是走一次昂贵的密码哈希
- 失败登录写审计，便于排查暴力破解
- 学生端令牌不能访问管理端接口（作用域隔离）
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.security import create_token
from app.db.session import session_scope
from app.models import AuditLog

pytestmark = pytest.mark.asyncio

ADMIN_PWD = "Admin@12345"


async def test_login_trims_surrounding_spaces(client):
    res = await client.post(
        "/api/v1/admin/auth/login",
        json={"username": "  admin  ", "password": ADMIN_PWD},
    )
    assert res.status_code == 200, res.text
    assert res.json()["access_token"]


async def test_login_rejects_inner_space(client):
    res = await client.post(
        "/api/v1/admin/auth/login",
        json={"username": "ad min", "password": ADMIN_PWD},
    )
    assert res.status_code == 422, res.text


async def test_login_rejects_blank_password(client):
    res = await client.post(
        "/api/v1/admin/auth/login",
        json={"username": "admin", "password": "        "},
    )
    assert res.status_code == 422, res.text


async def test_login_rejects_too_short_password(client):
    res = await client.post(
        "/api/v1/admin/auth/login",
        json={"username": "admin", "password": "12345"},
    )
    assert res.status_code == 422, res.text


async def test_failed_login_is_audited(client):
    probe = f"probe_{uuid.uuid4().hex[:8]}"
    res = await client.post(
        "/api/v1/admin/auth/login",
        json={"username": probe, "password": "Wrong@12345"},
    )
    assert res.status_code == 401, res.text

    async with session_scope() as db:
        row = (
            await db.execute(
                select(AuditLog)
                .where(AuditLog.action == "login_failed", AuditLog.target == probe)
                .order_by(AuditLog.created_at.desc())
            )
        ).scalars().first()
    assert row is not None
    assert row.success is False
    assert row.module == "auth"
    assert "密码" in str(row.detail.get("reason", ""))


async def test_admin_endpoint_rejects_student_scope_token(client):
    token = create_token(str(uuid.uuid4()), "access", {"scope": "student"})
    res = await client.get(
        "/api/v1/admin/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 401, res.text
    assert "登录状态无效" in res.json()["message"]


async def test_admin_endpoint_rejects_token_without_scope(client):
    token = create_token(str(uuid.uuid4()), "access")
    res = await client.get(
        "/api/v1/admin/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 401, res.text
