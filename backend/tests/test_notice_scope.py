"""公告与问答反馈的跨校隔离。"""

from __future__ import annotations

import re

import pytest

pytestmark = pytest.mark.asyncio

STUDENT_NO = "2026010101"
STUDENT_PWD = "010101Qm"


async def _school_ids(client, admin_headers) -> dict[str, str]:
    rows = (await client.get("/api/v1/admin/schools", headers=admin_headers)).json()
    return {row["code"]: row["id"] for row in rows}


async def test_public_notice_requires_matching_school(client, admin_headers):
    ids = await _school_ids(client, admin_headers)
    qmu, ljut = ids["QMU"], ids["LJUT"]

    notices = (await client.get("/api/v1/public/notices", params={"school_id": qmu})).json()
    assert notices, "演示数据应至少有一条公告"
    notice_id = notices[0]["id"]

    assert (
        await client.get(f"/api/v1/public/notices/{notice_id}")
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/public/notices/{notice_id}", params={"school_id": ljut})
    ).status_code == 404
    ok = await client.get(f"/api/v1/public/notices/{notice_id}", params={"school_id": qmu})
    assert ok.status_code == 200


async def test_student_cannot_read_other_school_notice(client, admin_headers, demo_school):
    ids = await _school_ids(client, admin_headers)
    notice = (
        await client.get("/api/v1/public/notices", params={"school_id": ids["LJUT"]})
    ).json()
    if not notice:
        pytest.skip("LJUT 模板没有公告数据")

    login = await client.post(
        "/api/v1/student/auth/login",
        json={
            "school_id": demo_school["id"],
            "student_no": STUDENT_NO,
            "password": STUDENT_PWD,
            "consent": True,
        },
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    res = await client.get(f"/api/v1/student/notice/{notice[0]['id']}", headers=headers)
    assert res.status_code == 404


async def test_feedback_cannot_cross_school(client, admin_headers, demo_school):
    ids = await _school_ids(client, admin_headers)
    login = await client.post(
        "/api/v1/student/auth/login",
        json={
            "school_id": demo_school["id"],
            "student_no": STUDENT_NO,
            "password": STUDENT_PWD,
            "consent": True,
        },
    )
    student_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    asked = await client.post(
        "/api/v1/student/chat/stream", headers=student_headers, json={"question": "报到时间"}
    )
    session_id = re.search(r'"session_id"\s*:\s*"([^"]+)"', asked.text).group(1)

    messages = (
        await client.get(
            f"/api/v1/student/chat/sessions/{session_id}/messages", headers=student_headers
        )
    ).json()
    assert messages
    message_id = messages[0]["id"]

    cross = await client.post(
        f"/api/v1/admin/system/chat-messages/{message_id}/feedback",
        headers={**admin_headers, "X-School-Id": ids["LJUT"]},
        params={"feedback": 1},
    )
    assert cross.status_code == 404

    ok = await client.post(
        f"/api/v1/admin/system/chat-messages/{message_id}/feedback",
        headers={**admin_headers, "X-School-Id": ids["QMU"]},
        params={"feedback": -1},
    )
    assert ok.status_code == 200
