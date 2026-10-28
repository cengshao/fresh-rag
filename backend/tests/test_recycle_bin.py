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
