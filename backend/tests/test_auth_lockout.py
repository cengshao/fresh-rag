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
