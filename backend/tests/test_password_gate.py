"""管理端强制改密：未改密只能访问白名单接口。"""

from __future__ import annotations

import pytest

from app.core.config import settings

pytestmark = pytest.mark.asyncio

PASSWORD = "Gate@12345"
NEW_PASSWORD = "Gate@2026new"


async def _create_and_reset(client, admin_headers, username: str) -> dict:
    roles = (await client.get("/api/v1/admin/users/roles/list", headers=admin_headers)).json()
    role = next(r for r in roles if r["code"] == "counselor")
    created = await client.post(
        "/api/v1/admin/users",
        headers=admin_headers,
        json={
            "username": username,
            "password": PASSWORD,
            "name": "改密门禁测试",
            "role_id": role["id"],
        },
    )
    assert created.status_code == 201, created.text
    user = created.json()
    reset = await client.post(
        f"/api/v1/admin/users/{user['id']}/reset-password",
        headers=admin_headers,
        json={"new_password": PASSWORD},
    )
    assert reset.status_code == 200, reset.text
    return user


async def test_unverified_password_cannot_touch_business_api(
    client, admin_headers, monkeypatch
):
    user = await _create_and_reset(client, admin_headers, "gate_user")
    login = await client.post(
        "/api/v1/admin/auth/login",
        json={"username": user["username"], "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    assert login.json()["must_change_password"] is True
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    monkeypatch.setattr(settings, "ENFORCE_PASSWORD_CHANGE", True)

    blocked = await client.get("/api/v1/admin/students", headers=headers)
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "PASSWORD_CHANGE_REQUIRED"

    me = await client.get("/api/v1/admin/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["must_change_password"] is True

    changed = await client.post(
        "/api/v1/admin/auth/change-password",
        headers=headers,
        json={"old_password": PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert changed.status_code == 200, changed.text

    # 改密后旧 access 因 pv 失配失效，重新登录才能继续
    relogin = await client.post(
        "/api/v1/admin/auth/login",
        json={"username": user["username"], "password": NEW_PASSWORD},
    )
    assert relogin.status_code == 200
    assert relogin.json()["must_change_password"] is False
    ok = await client.get(
        "/api/v1/admin/students",
        headers={"Authorization": f"Bearer {relogin.json()['access_token']}"},
    )
    assert ok.status_code == 200, ok.text
