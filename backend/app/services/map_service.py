"""地图相关计算：球面距离、折线生成、步行耗时估算。"""

from __future__ import annotations

import math
from typing import Any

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
