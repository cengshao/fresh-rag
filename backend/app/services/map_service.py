"""地图相关计算：球面距离、折线生成、步行耗时估算。"""

from __future__ import annotations

import math
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

EARTH_RADIUS_M = 6371008.8
WALK_SPEED_MPS = 1.25  # 约 4.5 km/h
SHUTTLE_SPEED_MPS = 6.0


def haversine_m(lng1: float, lat1: float, lng2: float, lat2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def estimate_route(
    start: tuple[float, float],
    end: tuple[float, float],
    waypoints: list[dict[str, Any]] | None = None,
    route_type: str = "walk",
) -> dict[str, Any]:
    """按途经点累加距离，乘以路网绕行系数得到估算距离与耗时。"""
    pts: list[tuple[float, float]] = [start]
    for wp in waypoints or []:
        try:
            pts.append((float(wp["longitude"]), float(wp["latitude"])))
        except (KeyError, TypeError, ValueError):
            continue
    pts.append(end)

    straight = sum(
        haversine_m(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1])
        for i in range(len(pts) - 1)
    )
    detour = 1.25 if route_type in ("walk", "drive") else 1.15
    distance = int(round(straight * detour))
    speed = SHUTTLE_SPEED_MPS if route_type in ("shuttle", "bus") else WALK_SPEED_MPS
    duration = max(1, int(round(distance / speed / 60)))
    polyline = ";".join(f"{lng:.6f},{lat:.6f}" for lng, lat in pts)
    return {"distance_m": distance, "duration_min": duration, "polyline": polyline}


def point_in_campus(
    lng: float, lat: float, center_lng: float, center_lat: float, radius_km: float = 5.0
) -> bool:
    return haversine_m(lng, lat, center_lng, center_lat) <= radius_km * 1000


def refresh_route_geometry(route: Any, start: Any, end: Any) -> None:
    """按起终点重算路线；路由、拖拽、表单更新共用同一份逻辑。"""
    result = estimate_route(
        (start.longitude, start.latitude),
        (end.longitude, end.latitude),
        route.waypoints,
        route.route_type,
    )
    route.distance_m = result["distance_m"]
    route.duration_min = result["duration_min"]
    route.polyline = result["polyline"]


async def recalc_routes_for_point(db: AsyncSession, point: Any) -> list[Any]:
    """重算以该点位为起点或终点的所有路线，返回受影响的路线。"""
    from app.models import MapPoint, MapRoute

    routes = (
        await db.execute(
            select(MapRoute).where(
                MapRoute.school_id == point.school_id,
                MapRoute.campus_id == point.campus_id,
                or_(
                    MapRoute.from_point_id == point.id,
                    MapRoute.to_point_id == point.id,
                ),
            )
        )
    ).scalars().all()
    if not routes:
        return []

    point_ids = {
        point_id
        for route in routes
        for point_id in (route.from_point_id, route.to_point_id)
        if point_id is not None
    }
    lookup = {
        row.id: row
        for row in (
            await db.execute(select(MapPoint).where(MapPoint.id.in_(point_ids)))
        ).scalars().all()
    }

    touched: list[Any] = []
    for route in routes:
        start = lookup.get(route.from_point_id) if route.from_point_id else None
        end = lookup.get(route.to_point_id) if route.to_point_id else None
        if start is None or end is None:
            continue
        refresh_route_geometry(route, start, end)
        touched.append(route)
    if touched:
        await db.flush()
    return touched
