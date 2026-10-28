"""底图校准治理：快照、还原、换图判定与租户隔离。"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy import text

BOUNDS_API = "/api/v1/admin/school/campuses/{campus_id}/map-bounds"
RESTORE_API = "/api/v1/admin/school/campuses/{campus_id}/map-bounds/restore"
CAMPUS_API = "/api/v1/admin/school/campuses/{campus_id}"

BOUNDS_A = {
    "min_lng": 118.9440,
    "min_lat": 32.1120,
    "max_lng": 118.9545,
    "max_lat": 32.1185,
}
BOUNDS_B = {
    "min_lng": 118.9450,
    "min_lat": 32.1125,
    "max_lng": 118.9555,
    "max_lat": 32.1190,
}
BOUNDS_C = {
    "min_lng": 118.9460,
    "min_lat": 32.1130,
    "max_lng": 118.9565,
    "max_lat": 32.1195,
}


async def _get_campus(client, headers, campus_id: str) -> dict:
    res = await client.get("/api/v1/admin/school/campuses/all", headers=headers)
    assert res.status_code == 200, res.text
    return next(c for c in res.json() if c["id"] == campus_id)


def _bounds_of(campus: dict) -> dict[str, float]:
    return {
        "min_lng": campus["map_min_lng"],
        "min_lat": campus["map_min_lat"],
        "max_lng": campus["map_max_lng"],
        "max_lat": campus["map_max_lat"],
    }


@pytest.mark.asyncio
async def test_calibration_snapshot_and_restore(client, admin_headers, demo_campus_id):
    campus = await _get_campus(client, admin_headers, demo_campus_id)
    image = campus["base_map_image"]
    original = _bounds_of(campus)
    assert image

    res = await client.put(
        BOUNDS_API.format(campus_id=demo_campus_id), json=BOUNDS_A, headers=admin_headers
    )
    assert res.status_code == 200, res.text
    first = res.json()
    assert _bounds_of(first) == BOUNDS_A
    assert first["map_calibrated_image"] == image
    assert first["map_prev_bounds"]["image"] == image
    assert {k: first["map_prev_bounds"][k] for k in BOUNDS_A} == original

    res = await client.put(
        BOUNDS_API.format(campus_id=demo_campus_id), json=BOUNDS_B, headers=admin_headers
    )
    assert res.status_code == 200, res.text
    second = res.json()
    assert _bounds_of(second) == BOUNDS_B
    assert {k: second["map_prev_bounds"][k] for k in BOUNDS_A} == BOUNDS_A

    res = await client.post(
        RESTORE_API.format(campus_id=demo_campus_id), headers=admin_headers
    )
    assert res.status_code == 200, res.text
    restored = res.json()
    assert _bounds_of(restored) == BOUNDS_A
    # 还原本身可撤销：当前值被换进快照
    assert {k: restored["map_prev_bounds"][k] for k in BOUNDS_A} == BOUNDS_B

    # 再还原一次回到 B，验证“交换”而不是单向覆盖
    res = await client.post(
        RESTORE_API.format(campus_id=demo_campus_id), headers=admin_headers
    )
    assert res.status_code == 200, res.text
    assert _bounds_of(res.json()) == BOUNDS_B


@pytest.mark.asyncio
async def test_change_base_image_requires_recalibration(
    client, admin_headers, demo_campus_id
):
    campus = await _get_campus(client, admin_headers, demo_campus_id)
    original_image = campus["base_map_image"]
    original_calibrated = campus["map_calibrated_image"]
    original = _bounds_of(campus)

    try:
        # 模拟校区表单：换图时会把旧边界一起回显提交，不能被误判成“已重新校准”
        res = await client.put(
            CAMPUS_API.format(campus_id=demo_campus_id),
            json={"base_map_image": "/fresh-map-v2.jpg", **original},
            headers=admin_headers,
        )
        assert res.status_code == 200, res.text
        changed = res.json()
        assert changed["base_map_image"] == "/fresh-map-v2.jpg"
        # 旧边界属于旧图，标记不应被改成新图
        assert changed["map_calibrated_image"] == (original_calibrated or original_image)

        res = await client.post(
            RESTORE_API.format(campus_id=demo_campus_id), headers=admin_headers
        )
        assert res.status_code == 422, res.text
        assert "另一张底图" in res.json()["message"]

        # 在新图上完成一次校准后，快照才属于新图
        res = await client.put(
            BOUNDS_API.format(campus_id=demo_campus_id),
            json=BOUNDS_C,
            headers=admin_headers,
        )
        assert res.status_code == 200, res.text
        assert res.json()["map_calibrated_image"] == "/fresh-map-v2.jpg"
        assert res.json()["map_prev_bounds"]["image"] == original_image

        res = await client.post(
            RESTORE_API.format(campus_id=demo_campus_id), headers=admin_headers
        )
        assert res.status_code == 422
        assert "另一张底图" in res.json()["message"]
    finally:
        await client.put(
            CAMPUS_API.format(campus_id=demo_campus_id),
            json={"base_map_image": original_image},
            headers=admin_headers,
        )
        # 让标记回到原图，避免污染后续用例
        await client.put(
            BOUNDS_API.format(campus_id=demo_campus_id),
            json=BOUNDS_C,
            headers=admin_headers,
        )


@pytest.mark.asyncio
async def test_calibration_validation(client, admin_headers, demo_campus_id):
    url = BOUNDS_API.format(campus_id=demo_campus_id)

    res = await client.put(url, json={**BOUNDS_A, "min_lng": 118.96}, headers=admin_headers)
    assert res.status_code == 422
    assert "西边界" in res.json()["message"]

    res = await client.put(
        url,
        json={"min_lng": 118.0, "min_lat": 32.0, "max_lng": 119.5, "max_lat": 32.5},
        headers=admin_headers,
    )
    assert res.status_code == 422
    assert "超过 1 度" in res.json()["message"]

    res = await client.put(
        url,
        json={
            "min_lng": 118.950200,
            "min_lat": 32.115600,
            "max_lng": 118.9502005,
            "max_lat": 32.1156005,
        },
        headers=admin_headers,
    )
    assert res.status_code == 422
    assert "太近" in res.json()["message"]


@pytest.mark.asyncio
async def test_calibration_tenant_isolation(
    client, platform_headers, other_school, demo_campus_id
):
    other_headers = {**platform_headers, "X-School-Id": str(other_school["id"])}
    res = await client.put(
        BOUNDS_API.format(campus_id=demo_campus_id), json=BOUNDS_A, headers=other_headers
    )
    assert res.status_code == 404

    # 目标学校还没有底图，先拦在“未上传底图”
    res = await client.get("/api/v1/admin/school/campuses/all", headers=other_headers)
    assert res.status_code == 200, res.text
    campus_id = res.json()[0]["id"]
    res = await client.put(
        BOUNDS_API.format(campus_id=campus_id), json=BOUNDS_A, headers=other_headers
    )
    assert res.status_code == 422
    assert "上传底图" in res.json()["message"]


def _load_migration():
    path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "c3f8a1d5e927_campus_map_calibration.py"
    )
    spec = importlib.util.spec_from_file_location("campus_map_calibration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_calibration_migration_columns():
    module = _load_migration()
    assert module.missing_columns(set()) == ["map_calibrated_image", "map_prev_bounds"]
    assert module.missing_columns({"map_calibrated_image"}) == ["map_prev_bounds"]
    assert module.missing_columns({"map_calibrated_image", "map_prev_bounds"}) == []


def test_calibration_migration_is_idempotent():
    """light_migrate 先补过列时，再跑 alembic 不能报 duplicate column。"""
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    module = _load_migration()
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE campuses (id VARCHAR(32) PRIMARY KEY)"))
        context = MigrationContext.configure(conn)
        with Operations.context(context):
            module.upgrade()
        with Operations.context(context):
            module.upgrade()
        columns = {col["name"] for col in sa.inspect(conn).get_columns("campuses")}
    assert {"map_calibrated_image", "map_prev_bounds"} <= columns
