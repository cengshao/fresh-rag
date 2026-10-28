"""角色管理越权防护：非平台账号不能改全局角色，也不能越级授权。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio

PASSWORD = "RoleWriter@2026"


async def _roles(client, headers) -> list[dict]:
    res = await client.get("/api/v1/admin/users/roles/list", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


async def _sys_writer_headers(client, admin_headers, tag: str) -> dict:
    """平台超管建一个带 system:write 的校级账号，模拟最坏情况的越权者。"""
    created_role = await client.post(
        "/api/v1/admin/users/roles/list",
        headers=admin_headers,
        json={
            "code": f"sys_writer_{tag}",
            "name": f"系统写权限-{tag}",
            "permissions": ["system:read", "system:write"],
        },
    )
    assert created_role.status_code == 201, created_role.text
    role_id = created_role.json()["id"]

    username = f"sys_writer_{tag}"
    created_user = await client.post(
        "/api/v1/admin/users",
        headers=admin_headers,
        json={
            "username": username,
            "password": PASSWORD,
            "name": "系统写权限账号",
            "role_id": role_id,
        },
    )
    assert created_user.status_code == 201, created_user.text

    login = await client.post(
        "/api/v1/admin/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def test_school_level_writer_cannot_update_global_role(client, admin_headers):
    headers = await _sys_writer_headers(client, admin_headers, "update")
    roles = await _roles(client, headers)
    counselor = next(r for r in roles if r["code"] == "counselor")

    res = await client.put(
        f"/api/v1/admin/users/roles/{counselor['id']}",
        headers=headers,
        json={"name": "被篡改的角色"},
    )
    assert res.status_code == 403


async def test_school_level_writer_cannot_create_role(client, admin_headers):
    headers = await _sys_writer_headers(client, admin_headers, "create")

    res = await client.post(
        "/api/v1/admin/users/roles/list",
        headers=headers,
        json={"code": "evil_role", "name": "越权角色", "permissions": ["system:write"]},
    )
    assert res.status_code == 403


async def test_school_level_writer_cannot_assign_super_admin(client, admin_headers):
    headers = await _sys_writer_headers(client, admin_headers, "assign")
    roles = await _roles(client, headers)
    super_admin = next(r for r in roles if r["code"] == "super_admin")

    res = await client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "escalate_user",
            "password": "Escalate@2026",
            "name": "越权测试",
            "role_id": super_admin["id"],
        },
    )
    assert res.status_code == 403


async def test_platform_admin_cannot_edit_super_admin_role(client, admin_headers):
    roles = await _roles(client, admin_headers)
    super_admin = next(r for r in roles if r["code"] == "super_admin")

    res = await client.put(
        f"/api/v1/admin/users/roles/{super_admin['id']}",
        headers=admin_headers,
        json={"name": "改名"},
    )
    assert res.status_code == 422


async def test_platform_admin_can_manage_custom_role(client, admin_headers):
    created = await client.post(
        "/api/v1/admin/users/roles/list",
        headers=admin_headers,
        json={"code": "review_role", "name": "审核员", "permissions": ["student:read"]},
    )
    assert created.status_code == 201, created.text
    role = created.json()

    updated = await client.put(
        f"/api/v1/admin/users/roles/{role['id']}",
        headers=admin_headers,
        json={"description": "只读审核"},
    )
    assert updated.status_code == 200
    assert updated.json()["description"] == "只读审核"
