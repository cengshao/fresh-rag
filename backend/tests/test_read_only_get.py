"""GET 只读回归：首页/流程/新生详情/进度不再写 StudentFlowProgress。"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import delete, func, select

from app.db.session import SessionFactory
from app.models import StudentFlowProgress

pytestmark = pytest.mark.asyncio

_seq = 0


def _next_no() -> str:
    global _seq
    _seq += 1
    return f"ROG{_seq:07d}"


async def _count_rows(student_id: str) -> int:
    async with SessionFactory() as db:
        return int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(StudentFlowProgress)
                    .where(StudentFlowProgress.student_id == uuid.UUID(student_id))
                )
            ).scalar_one()
        )


async def _delete_rows(student_id: str) -> None:
    async with SessionFactory() as db:
        await db.execute(
            delete(StudentFlowProgress).where(
                StudentFlowProgress.student_id == uuid.UUID(student_id)
            )
        )
        await db.commit()


async def _new_student(client, admin_headers) -> tuple[str, dict, list[dict]]:
    student_no = _next_no()
    school = (await client.get("/api/v1/admin/school", headers=admin_headers)).json()
    campus = (
        await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)
    ).json()[0]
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
    created = await client.post(
        "/api/v1/admin/students",
        headers=admin_headers,
        json={
            "campus_id": campus["id"],
            "student_no": student_no,
            "name": "只读测试生",
            "gender": "男",
            "phone": "13800006666",
            "department_id": depts[0]["id"],
            "major_id": majors[0]["id"],
        },
    )
    assert created.status_code in (200, 201), created.text
    student_id = created.json()["id"]

    login = await client.post(
        "/api/v1/student/auth/login",
        json={
            "school_id": school["id"],
            "student_no": student_no,
            "password": f"{student_no[-6:]}Qm",
            "consent": True,
        },
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    flow = (await client.get("/api/v1/student/flow", headers=headers)).json()["items"]
    return student_id, headers, flow


async def test_get_endpoints_do_not_create_progress_rows(client, admin_headers):
    student_id, headers, flow = await _new_student(client, admin_headers)
    before = await _count_rows(student_id)
    assert before > 0

    assert (await client.get("/api/v1/student/home", headers=headers)).status_code == 200
    assert (await client.get("/api/v1/student/flow", headers=headers)).status_code == 200
    node_id = flow[0]["node_id"]
    assert (
        await client.get(f"/api/v1/student/flow/{node_id}", headers=headers)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/admin/students/{student_id}", headers=admin_headers)
    ).status_code == 200
    assert (
        await client.get(
            f"/api/v1/admin/students/{student_id}/progress", headers=admin_headers
        )
    ).status_code == 200

    assert await _count_rows(student_id) == before


async def test_legacy_student_get_is_pending_and_submit_materializes(client, admin_headers):
    student_id, headers, flow = await _new_student(client, admin_headers)
    await _delete_rows(student_id)
    assert await _count_rows(student_id) == 0

    home = await client.get("/api/v1/student/home", headers=headers)
    assert home.status_code == 200, home.text
    assert home.json()["progress"]["percent"] == 0
    assert await _count_rows(student_id) == 0

    node_id = flow[0]["node_id"]
    # 即使表单校验失败，写路径也应先补齐进度行
    await client.post(
        f"/api/v1/student/flow/{node_id}/submit",
        headers=headers,
        json={"form_data": {}},
    )
    assert await _count_rows(student_id) > 0


async def test_concurrent_get_does_not_raise_unique_conflict(client, admin_headers):
    student_id, headers, _ = await _new_student(client, admin_headers)
    await _delete_rows(student_id)

    results = await asyncio.gather(
        client.get("/api/v1/student/home", headers=headers),
        client.get("/api/v1/student/home", headers=headers),
    )
    assert [r.status_code for r in results] == [200, 200]
    assert await _count_rows(student_id) == 0
