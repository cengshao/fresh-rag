"""问答会话归属：不能拿同校同学的 session_id 把别人的历史带进 prompt。"""

from __future__ import annotations

import json
import re

import pytest

pytestmark = pytest.mark.asyncio

_seq = 0


def _next_no() -> str:
    global _seq
    _seq += 1
    return f"2026{800000 + _seq:06d}"


async def _create_student(client, admin_headers) -> tuple[str, str, str, str]:
    campus = (await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)).json()[0]
    school = (await client.get("/api/v1/admin/school", headers=admin_headers)).json()
    depts = (
        await client.get(
            "/api/v1/admin/school/departments/all",
            headers=admin_headers,
            params={"campus_id": campus["id"]},
        )
    ).json()
    majors = (
        await client.get(
            "/api/v1/admin/school/majors/all",
            headers=admin_headers,
            params={"parent_id": depts[0]["id"]},
        )
    ).json()
    no = _next_no()
    res = await client.post(
        "/api/v1/admin/students",
        headers=admin_headers,
        json={
            "campus_id": campus["id"],
            "student_no": no,
            "name": f"问答学生{no[-2:]}",
            "gender": "男",
            "department_id": depts[0]["id"],
            "major_id": majors[0]["id"],
        },
    )
    assert res.status_code in (200, 201), res.text
    return school["id"], no, f"{no[-6:]}Qm", res.json()["id"]


async def _login(client, school_id: str, no: str, pwd: str) -> dict:
    res = await client.post(
        "/api/v1/student/auth/login",
        json={"school_id": school_id, "student_no": no, "password": pwd, "consent": True},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _meta_session_id(body: str) -> str:
    match = re.search(r"event: meta\ndata: (\{.*?\})\n\n", body, re.S)
    assert match, body[:500]
    return json.loads(match.group(1))["session_id"]


async def test_cannot_hijack_same_school_session(client, admin_headers):
    school_id, no_a, pwd_a, _ = await _create_student(client, admin_headers)
    _, no_b, pwd_b, _ = await _create_student(client, admin_headers)
    headers_a = await _login(client, school_id, no_a, pwd_a)
    headers_b = await _login(client, school_id, no_b, pwd_b)

    asked = await client.post(
        "/api/v1/student/chat/stream", headers=headers_b, json={"question": "报到要带什么材料"}
    )
    assert asked.status_code == 200, asked.text
    session_id = _meta_session_id(asked.text)

    hijacked = await client.post(
        "/api/v1/student/chat/stream",
        headers=headers_a,
        json={"question": "刚才问了什么", "session_id": session_id},
    )
    assert hijacked.status_code == 404

    own = await client.post(
        "/api/v1/student/chat/stream", headers=headers_a, json={"question": "宿舍怎么走"}
    )
    assert own.status_code == 200
    assert _meta_session_id(own.text) != session_id
