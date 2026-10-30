"""令牌生命周期：刷新轮换、重放拒绝、登出与改密吊销。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio

PASSWORD = "Lifecycle@2026"


async def _create_user(client, admin_headers, username: str) -> dict:
    roles = (await client.get("/api/v1/admin/users/roles/list", headers=admin_headers)).json()
    role = next(r for r in roles if r["code"] == "counselor")
    res = await client.post(
        "/api/v1/admin/users",
        headers=admin_headers,
        json={
            "username": username,
            "password": PASSWORD,
            "name": "令牌测试员",
            "role_id": role["id"],
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


async def _login(client, username: str) -> dict:
    res = await client.post(
        "/api/v1/admin/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert res.status_code == 200, res.text
    return res.json()


async def test_refresh_token_is_rotated_and_replay_rejected(client, admin_headers):
    user = await _create_user(client, admin_headers, "refresh_rotate")
    tokens = await _login(client, user["username"])

    first = await client.post(
        "/api/v1/admin/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert first.status_code == 200, first.text
    new_refresh = first.json()["refresh_token"]
    assert new_refresh != tokens["refresh_token"]

    # 旧刷新令牌重放 → 401
    replay = await client.post(
        "/api/v1/admin/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert replay.status_code == 401

    # 新刷新令牌仍可用
    again = await client.post(
        "/api/v1/admin/auth/refresh", json={"refresh_token": new_refresh}
    )
    assert again.status_code == 200


async def test_logout_revokes_current_access_token(client, admin_headers):
    user = await _create_user(client, admin_headers, "logout_revoke")
    tokens = await _login(client, user["username"])
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    assert (await client.get("/api/v1/admin/auth/me", headers=headers)).status_code == 200
    assert (await client.post("/api/v1/admin/auth/logout", headers=headers)).status_code == 200
    assert (await client.get("/api/v1/admin/auth/me", headers=headers)).status_code == 401


async def test_logout_revokes_refresh_token(client, admin_headers):
    """登出必须同时吊销 refresh，否则 7 天内仍可换出新 access。"""
    user = await _create_user(client, admin_headers, "logout_refresh")
    tokens = await _login(client, user["username"])
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    logout = await client.post(
        "/api/v1/admin/auth/logout",
        headers=headers,
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert logout.status_code == 200, logout.text

    replay = await client.post(
        "/api/v1/admin/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert replay.status_code == 401


async def test_password_change_invalidates_old_refresh_token(client, admin_headers):
    user = await _create_user(client, admin_headers, "pwd_revoke")
    tokens = await _login(client, user["username"])
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    changed = await client.post(
        "/api/v1/admin/auth/change-password",
        headers=headers,
        json={"old_password": PASSWORD, "new_password": "Changed@2026"},
    )
    assert changed.status_code == 200, changed.text

    stale = await client.post(
        "/api/v1/admin/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert stale.status_code == 401
