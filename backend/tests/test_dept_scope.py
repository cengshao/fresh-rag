"""院系级角色的数据范围：列表、详情、导出、待办都要收口到本院系。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio

CS_DEPT = "计算机与人工智能学院"


async def _counselor_headers(client) -> dict:
    res = await client.post(
        "/api/v1/admin/auth/login",
        json={"username": "counselor01", "password": "Counselor@123"},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def test_counselor_sees_only_own_department(client, admin_headers):
    ch = await _counselor_headers(client)
    all_rows = (await client.get("/api/v1/admin/students", headers=admin_headers, params={"size": 100})).json()
    mine = (await client.get("/api/v1/admin/students", headers=ch, params={"size": 100})).json()

    assert mine["total"] >= 1
    assert mine["total"] <= all_rows["total"]
    assert {i["department_name"] for i in mine["items"]} == {CS_DEPT}


async def test_counselor_cannot_ignore_scope_by_query(client, admin_headers):
    """即使显式传别的院系 id，也只能拿到本院系（服务端忽略入参）。"""
    ch = await _counselor_headers(client)
    depts = (await client.get("/api/v1/admin/school/departments/all", headers=admin_headers)).json()
    other = next(d for d in depts if d["name"] != CS_DEPT)

    res = await client.get(
        "/api/v1/admin/students", headers=ch, params={"department_id": other["id"], "size": 100}
    )
    assert res.status_code == 200
    assert {i["department_name"] for i in res.json()["items"]} == {CS_DEPT}


async def test_counselor_cannot_read_other_department_student(client, admin_headers):
    ch = await _counselor_headers(client)
    all_rows = (await client.get("/api/v1/admin/students", headers=admin_headers, params={"size": 100})).json()
    outsider = next(i for i in all_rows["items"] if i["department_name"] != CS_DEPT)

    res = await client.get(f"/api/v1/admin/students/{outsider['id']}", headers=ch)
    assert res.status_code == 404


async def test_counselor_export_excludes_other_departments(client, admin_headers):
    ch = await _counselor_headers(client)
    all_rows = (await client.get("/api/v1/admin/students", headers=admin_headers, params={"size": 100})).json()
    outsider = next(i for i in all_rows["items"] if i["department_name"] != CS_DEPT)

    res = await client.get("/api/v1/admin/students/export", headers=ch)
    assert res.status_code == 200
    assert outsider["name"] not in res.text or outsider["name"] == ""


async def test_counselor_stats_scoped(client, admin_headers):
    ch = await _counselor_headers(client)
    mine = (await client.get("/api/v1/admin/students/stats", headers=ch)).json()
    depts = {row["name"] for row in mine["by_department"]}
    assert depts <= {CS_DEPT, "未分配"}
