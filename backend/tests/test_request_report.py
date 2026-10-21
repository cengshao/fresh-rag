"""申请单、接站、报表与平台运营测试。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio

_seq = 800


def _next_no() -> str:
    global _seq
    _seq += 1
    return f"2026{_seq:06d}"


async def _student(client, admin_headers) -> tuple[dict, dict]:
    school = (await client.get("/api/v1/admin/school", headers=admin_headers)).json()
    campus = (await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)).json()[0]
    no = _next_no()
    created = await client.post(
        "/api/v1/admin/students",
        headers=admin_headers,
        json={
            "campus_id": campus["id"], "student_no": no, "name": f"申请测试{no[-2:]}",
            "gender": "女",
        },
    )
    assert created.status_code in (200, 201), created.text
    login = await client.post(
        "/api/v1/student/auth/login",
        json={"school_id": school["id"], "student_no": no, "password": f"{no[-6:]}Qm", "consent": True},
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}, created.json()


async def test_green_channel_flow(client, admin_headers):
    sh, student = await _student(client, admin_headers)

    created = await client.post(
        "/api/v1/student/requests",
        headers=sh,
        json={"request_type": "green_channel",
              "form_data": {"困难类型": "低保家庭", "情况说明": "家庭收入较低"}},
    )
    assert created.status_code == 200, created.text
    req_id = created.json()["id"]

    # 同一类型不能重复提交
    dup = await client.post(
        "/api/v1/student/requests",
        headers=sh,
        json={"request_type": "green_channel", "form_data": {}},
    )
    assert dup.status_code == 409

    listed = (await client.get("/api/v1/admin/requests", headers=admin_headers, params={"status": "pending"})).json()
    assert any(i["id"] == req_id for i in listed["items"])

    approved = await client.post(
        f"/api/v1/admin/requests/{req_id}/review",
        headers=admin_headers,
        json={"status": "approved", "comment": "情况属实，予以缓交"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    mine = (await client.get("/api/v1/student/requests", headers=sh)).json()
    assert mine["items"][0]["status"] == "approved"

    # 审批结果会推送站内消息
    msgs = (await client.get("/api/v1/student/messages", headers=sh)).json()
    assert any("绿色通道" in m["title"] for m in msgs["items"])


async def test_arrival_and_supply(client, admin_headers):
    sh, student = await _student(client, admin_headers)

    saved = await client.post(
        "/api/v1/student/requests/arrival",
        headers=sh,
        json={
            "arrive_at": "2026-09-05T09:30:00+08:00", "transport_type": "high_speed",
            "transport_no": "G7022", "station": "南京南站", "companions": 2,
            "need_pickup": True, "note": "行李较多",
        },
    )
    assert saved.status_code == 200, saved.text

    arrivals = (await client.get("/api/v1/admin/requests/arrivals", headers=admin_headers)).json()
    assert arrivals["pickup_count"] >= 1
    assert any(a["student_no"] == student["student_no"] for a in arrivals["items"])

    supply = await client.post(
        "/api/v1/student/requests/supply",
        headers=sh,
        json={"item_type": "uniform", "size": "L", "qty": 2},
    )
    assert supply.status_code == 200
    stats = (await client.get("/api/v1/admin/requests/supplies", headers=admin_headers)).json()
    assert stats["by_size"].get("L", 0) >= 2


async def test_reports_overview_and_risk(client, admin_headers):
    overview = (await client.get("/api/v1/admin/reports/overview", headers=admin_headers)).json()
    assert overview["total"] >= 1
    assert isinstance(overview["departments"], list)
    assert isinstance(overview["funnel"], list)

    risk = (await client.get("/api/v1/admin/reports/at-risk", headers=admin_headers)).json()
    assert "items" in risk
    assert risk["stage"]

    export = await client.get("/api/v1/admin/reports/export", headers=admin_headers)
    assert export.status_code == 200
    assert "text/csv" in export.headers["content-type"]


async def test_platform_templates_and_usage(client, admin_headers):
    templates = (await client.get("/api/v1/admin/platform/school-templates", headers=admin_headers)).json()
    keys = {t["key"] for t in templates}
    assert {"comprehensive", "medical", "arts"} <= keys

    schools = (await client.get("/api/v1/admin/schools", headers=admin_headers)).json()
    school_id = next(s["id"] for s in schools if s["code"] == "QMU")
    usage = (await client.get(f"/api/v1/admin/platform/schools/{school_id}/usage", headers=admin_headers)).json()
    assert usage["students"] >= 1

    exported = (
        await client.get(f"/api/v1/admin/platform/schools/{school_id}/export-config", headers=admin_headers)
    ).json()
    assert exported["school"]["code"]


async def test_platform_announcement_visible_to_all_schools(client, admin_headers):
    created = await client.post(
        "/api/v1/admin/platform/announcements",
        headers=admin_headers,
        json={"title": "平台维护通知", "content": "本周日 22:00 系统维护", "notice_type": "urgent"},
    )
    assert created.status_code == 200, created.text

    school = (await client.get("/api/v1/admin/school", headers=admin_headers)).json()
    notices = (await client.get("/api/v1/public/notices", params={"school_id": school["id"]})).json()
    assert any(n["title"] == "平台维护通知" for n in notices)


async def test_ai_actions_in_stream(client, admin_headers):
    sh, _ = await _student(client, admin_headers)
    text = ""
    async with client.stream(
        "POST", "/api/v1/student/chat/stream", headers=sh,
        json={"question": "宿舍床位怎么选？"},
    ) as response:
        async for chunk in response.aiter_text():
            text += chunk
            if "event: done" in text:
                break
    assert "actions" in text
