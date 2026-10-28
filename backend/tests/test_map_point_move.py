"""拖拽移动点位：坐标保存、关联路线重算、越界与租户隔离。"""

from __future__ import annotations

import pytest

POINTS_API = "/api/v1/admin/map/points"
ROUTES_API = "/api/v1/admin/map/routes"
MOVE_API = "/api/v1/admin/map/points/{point_id}/move"


async def _map_data(client, headers, campus_id: str) -> tuple[list[dict], list[dict]]:
    points = await client.get(
        f"{POINTS_API}/all", params={"campus_id": campus_id}, headers=headers
    )
    routes = await client.get(
        f"{ROUTES_API}/all", params={"campus_id": campus_id}, headers=headers
    )
    assert points.status_code == 200, points.text
    assert routes.status_code == 200, routes.text
    return points.json(), routes.json()


def _route_of(routes: list[dict], point_id: str) -> dict:
    """优先取该点位作为起点的路线，便于断言折线首点就是移动后的坐标。"""
    outbound = [route for route in routes if route["from_point_id"] == point_id]
    matched = outbound or [
        route
        for route in routes
        if route["from_point_id"] == point_id or route["to_point_id"] == point_id
    ]
    assert matched, "演示数据应至少有一条路线经过该点位"
    return matched[0]


def _polyline_start(route: dict) -> tuple[float, float]:
    lng, lat = route["polyline"].split(";")[0].split(",")
    return float(lng), float(lat)


@pytest.mark.asyncio
async def test_move_point_recalculates_routes(client, admin_headers, demo_campus_id):
    points, routes = await _map_data(client, admin_headers, demo_campus_id)
    point = next(p for p in points if p["name"] == "南门新生接待总站")
    route = _route_of(routes, point["id"])
    old_distance = route["distance_m"]

    new_lng = round(point["longitude"] + 0.0008, 6)
    new_lat = round(point["latitude"] + 0.0004, 6)
    res = await client.post(
        MOVE_API.format(point_id=point["id"]),
        json={"longitude": new_lng, "latitude": new_lat},
        headers=admin_headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["point"]["longitude"] == new_lng
    assert body["point"]["latitude"] == new_lat

    moved_route = next(r for r in body["routes"] if r["id"] == route["id"])
    assert moved_route["distance_m"] != old_distance
    assert _polyline_start(moved_route) == (new_lng, new_lat)

    # 已落库，重新拉取仍生效
    refreshed = await client.get(
        f"{ROUTES_API}/{route['id']}", headers=admin_headers
    )
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["distance_m"] == moved_route["distance_m"]
    assert refreshed.json()["polyline"] == moved_route["polyline"]


@pytest.mark.asyncio
async def test_move_point_rejects_far_coordinates(client, admin_headers, demo_campus_id):
    points, _routes = await _map_data(client, admin_headers, demo_campus_id)
    point = points[0]
    res = await client.post(
        MOVE_API.format(point_id=point["id"]),
        json={"longitude": point["longitude"] + 0.2, "latitude": point["latitude"]},
        headers=admin_headers,
    )
    assert res.status_code == 422, res.text
    assert "5 公里" in res.json()["message"]

    refreshed = await client.get(f"{POINTS_API}/{point['id']}", headers=admin_headers)
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["longitude"] == point["longitude"]


@pytest.mark.asyncio
async def test_move_point_tenant_isolation(
    client, admin_headers, platform_headers, other_school, demo_campus_id
):
    other_headers = {**platform_headers, "X-School-Id": str(other_school["id"])}
    points, _routes = await _map_data(client, admin_headers, demo_campus_id)
    point = points[0]
    res = await client.post(
        MOVE_API.format(point_id=point["id"]),
        json={"longitude": point["longitude"], "latitude": point["latitude"]},
        headers=other_headers,
    )
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_update_point_coordinates_via_form(client, admin_headers, demo_campus_id):
    """表单改经纬度也要重算路线，避免只有拖拽才联动的漏洞。"""
    points, routes = await _map_data(client, admin_headers, demo_campus_id)
    point = next(p for p in points if p["name"] == "计算机楼 A 座")
    route = _route_of(routes, point["id"])
    old_distance = route["distance_m"]

    new_lng = round(point["longitude"] - 0.0006, 6)
    res = await client.put(
        f"{POINTS_API}/{point['id']}",
        json={"longitude": new_lng},
        headers=admin_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["longitude"] == new_lng

    refreshed = await client.get(f"{ROUTES_API}/{route['id']}", headers=admin_headers)
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["distance_m"] != old_distance
    assert refreshed.json()["polyline"].split(";")[0].startswith(f"{new_lng:.6f}")
