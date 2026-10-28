"""新生档案外键必须属于本校，避免跨租户注入。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio

_seq = 0


def _next_no() -> str:
    global _seq
    _seq += 1
    return f"2026{700000 + _seq:06d}"


async def _ctx(client, admin_headers) -> tuple[str, str, str]:
    campus = (await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)).json()[0]
    schools = (await client.get("/api/v1/admin/schools", headers=admin_headers)).json()
    ljut = next(s for s in schools if s["code"] == "LJUT")
    depts = (
        await client.get(
            "/api/v1/admin/school/departments/all",
            headers={**admin_headers, "X-School-Id": ljut["id"]},
            params={"campus_id": (await client.get(
                "/api/v1/admin/school/campuses/all",
                headers={**admin_headers, "X-School-Id": ljut["id"]},
            )).json()[0]["id"]},
        )
    ).json()
    return campus["id"], ljut["id"], depts[0]["id"]


async def test_create_student_with_foreign_department_is_rejected(client, admin_headers):
    campus_id, _, foreign_dept = await _ctx(client, admin_headers)
    res = await client.post(
        "/api/v1/admin/students",
        headers=admin_headers,
        json={
            "campus_id": campus_id,
            "student_no": _next_no(),
            "name": "跨校院系",
            "gender": "男",
            "department_id": foreign_dept,
        },
    )
    assert res.status_code == 422
    assert "院系" in res.json()["message"]


async def test_update_student_to_foreign_department_is_rejected(client, admin_headers):
    campus_id, _, foreign_dept = await _ctx(client, admin_headers)
    no = _next_no()
    created = await client.post(
        "/api/v1/admin/students",
        headers=admin_headers,
        json={"campus_id": campus_id, "student_no": no, "name": "本校学生", "gender": "女"},
    )
    assert created.status_code in (200, 201), created.text
    student_id = created.json()["id"]

    res = await client.put(
        f"/api/v1/admin/students/{student_id}",
        headers=admin_headers,
        json={"department_id": foreign_dept},
    )
    assert res.status_code == 422
    assert "院系" in res.json()["message"]
