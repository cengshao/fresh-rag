"""高危删除进回收站，可恢复、可彻底删除。"""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_map_point_delete_restore_and_purge(client, admin_headers):
    campuses = await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)
    campus_id = campuses.json()[0]["id"]

    # 用临时点位测试，避免动到演示数据
    created = await client.post(
        "/api/v1/admin/map/points",
        json={
            "campus_id": campus_id,
            "name": "回收站测试点",
            "category": "other",
            "longitude": 118.9502,
            "latitude": 32.1156,
            "is_public": False,
        },
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    point_id = created.json()["id"]

    deleted = await client.delete(
        f"/api/v1/admin/map/points/{point_id}", headers=admin_headers
    )
    assert deleted.status_code == 200, deleted.text
    recycle_id = deleted.json()["recycle_id"]
    assert recycle_id

    entries = await client.get("/api/v1/admin/recycle-bin", headers=admin_headers)
    assert entries.status_code == 200, entries.text
    row = next(e for e in entries.json()["items"] if e["id"] == recycle_id)
    assert row["entity"] == "map_points"
    assert row["name"] == "回收站测试点"

    restored = await client.post(
        f"/api/v1/admin/recycle-bin/{recycle_id}/restore", headers=admin_headers
    )
    assert restored.status_code == 200, restored.text
    again = await client.get("/api/v1/admin/map/points/all", headers=admin_headers)
    assert any(p["id"] == point_id for p in again.json())

    # 再次删除后彻底清除
    deleted = await client.delete(
        f"/api/v1/admin/map/points/{point_id}", headers=admin_headers
    )
    recycle_id = deleted.json()["recycle_id"]
    purged = await client.delete(
        f"/api/v1/admin/recycle-bin/{recycle_id}", headers=admin_headers
    )
    assert purged.status_code == 200, purged.text
    entries = await client.get("/api/v1/admin/recycle-bin", headers=admin_headers)
    assert all(e["id"] != recycle_id for e in entries.json()["items"])

@pytest.mark.asyncio
async def test_soft_deleted_student_can_be_restored(client, admin_headers):
    campus = (await client.get("/api/v1/admin/school/campuses/all", headers=admin_headers)).json()[0]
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
            "student_no": "2099RESTORE1",
            "name": "回收站新生",
            "gender": "男",
            "department_id": depts[0]["id"],
            "major_id": majors[0]["id"],
        },
    )
    assert created.status_code in (200, 201), created.text
    student_id = created.json()["id"]

    deleted = await client.delete(
        f"/api/v1/admin/students/{student_id}", headers=admin_headers
    )
    assert deleted.status_code == 200, deleted.text
    listed = await client.get(
        "/api/v1/admin/recycle-bin/soft-deleted", headers=admin_headers
    )
    assert listed.status_code == 200, listed.text
    assert any(item["id"] == student_id for item in listed.json()["items"])

    restored = await client.post(
        f"/api/v1/admin/recycle-bin/soft-deleted/student/{student_id}/restore",
        headers=admin_headers,
    )
    assert restored.status_code == 200, restored.text
    detail = await client.get(
        f"/api/v1/admin/students/{student_id}", headers=admin_headers
    )
    assert detail.status_code == 200, detail.text
