"""学生端接口测试：登录、首页、进度推进、材料与地图。"""

from __future__ import annotations

import base64

import pytest

pytestmark = pytest.mark.asyncio

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


async def test_student_login_and_me(client, student_headers):
    res = await client.get("/api/v1/student/auth/me", headers=student_headers)
    assert res.status_code == 200
    assert res.json()["student_no"] == "2026010101"


async def test_student_logout_revokes_refresh_token(client, demo_school):
    login = await client.post(
        "/api/v1/student/auth/login",
        json={
            "school_id": str(demo_school["id"]),
            "student_no": "2026010101",
            "password": "010101Qm",
            "consent": True,
        },
    )
    assert login.status_code == 200, login.text
    tokens = login.json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    logout = await client.post(
        "/api/v1/student/auth/logout",
        headers=headers,
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert logout.status_code == 200, logout.text

    replay = await client.post(
        "/api/v1/student/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert replay.status_code == 401


async def test_admin_token_cannot_access_student_api(client, admin_headers):
    res = await client.get("/api/v1/student/home", headers=admin_headers)
    assert res.status_code == 401


async def test_home_aggregates_progress_and_notices(client, student_headers):
    res = await client.get("/api/v1/student/home", headers=student_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["student"]["student_no"] == "2026010101"
    assert body["progress"]["total"] >= 5
    assert isinstance(body["notices"], list)


async def test_flow_list_marks_blocked_nodes(client, student_headers):
    res = await client.get("/api/v1/student/flow", headers=student_headers)
    assert res.status_code == 200
    items = res.json()["items"]
    assert items[0]["blocked_by"] == []
    for item in items:
        if item["blocked_by"]:
            assert item["can_submit"] is False


async def test_submit_blocked_node_rejected(client, student_headers, admin_headers):
    flow = await client.get("/api/v1/student/flow", headers=student_headers)
    blocked = next((i for i in flow.json()["items"] if i["blocked_by"]), None)
    if blocked is None:
        pytest.skip("当前演示数据没有处于锁定状态的环节")
    res = await client.post(
        f"/api/v1/student/flow/{blocked['node_id']}/submit", headers=student_headers, json={"form_data": {}}
    )
    assert res.status_code == 422
    assert "前置" in res.json()["message"]


async def test_upload_requires_allowed_type(client, student_headers):
    flow = await client.get("/api/v1/student/flow", headers=student_headers)
    node = next((i for i in flow.json()["items"] if i["code"] == "material"), None)
    if node is None:
        pytest.skip("没有材料环节")
    res = await client.post(
        f"/api/v1/student/flow/{node['node_id']}/materials",
        headers=student_headers,
        files={"file": ("bad.exe", b"MZ", "application/octet-stream")},
        data={"material_key": "admission", "label": "录取通知书"},
    )
    assert res.status_code == 422
    assert res.json()["message"]


async def test_map_returns_points_and_routes(client, student_headers):
    me = await client.get("/api/v1/student/auth/me", headers=student_headers)
    campus_id = me.json()["campus_id"]
    res = await client.get("/api/v1/student/map", headers=student_headers, params={"campus_id": campus_id})
    assert res.status_code == 200
    body = res.json()
    assert len(body["points"]) >= 5
    assert all(p["longitude"] and p["latitude"] for p in body["points"])


async def test_chat_stream_returns_sse_frames(client, student_headers):
    async with client.stream(
        "POST",
        "/api/v1/student/chat/stream",
        headers=student_headers,
        json={"question": "报到需要带哪些材料？"},
    ) as response:
        assert response.status_code == 200
        text = ""
        async for chunk in response.aiter_text():
            text += chunk
            if "event: done" in text:
                break
    assert "event: meta" in text
    assert "event: delta" in text
    assert "event: done" in text


async def test_public_school_and_map(client, demo_school):
    schools = await client.get("/api/v1/public/schools")
    assert schools.status_code == 200
    assert len(schools.json()) >= 2

    # 多校时必须显式指定学校；不指定返回 404 而不是随便挑一所
    res = await client.get("/api/v1/public/school")
    assert res.status_code == 404

    res = await client.get("/api/v1/public/school", params={"school_id": str(demo_school["id"])})
    assert res.status_code == 200
    assert res.json()["code"] == "QMU"
    campus_id = res.json()["campuses"][0]["id"]

    res = await client.get(
        "/api/v1/public/map",
        params={"campus_id": campus_id, "school_id": str(demo_school["id"])},
    )
    assert res.status_code == 200
    assert "points" in res.json()
