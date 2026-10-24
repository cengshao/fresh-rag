"""把校区手绘底图与地图点位严格对齐。

思路：手绘平面图没有地理坐标，只能取两个（或更多）已知地物做定标。
本脚本内置了「福建理工大学鼓山校区」平面图（1080×644）上若干建筑的像素坐标，
把该图覆盖的经纬度矩形写入校区的 ``map_min/max_lng/lat``，并按同一矩形反算点位经纬度，
使管理端与 H5 端渲染出的点位正好落在对应建筑上。

用法（在仓库根目录执行）：

    backend/.venv/Scripts/python.exe backend/scripts/align_campus_map.py
    backend/.venv/Scripts/python.exe backend/scripts/align_campus_map.py --school 启明大学 --campus 仙林主校区

换图或换校区时，改 ``PIXELS`` 里的像素坐标（以图片原始像素为准）与 ``SPAN_LNG`` 即可。
脚本可重复执行，结果幂等。
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import select  # noqa: E402

from app.db.light_migrate import ensure_columns  # noqa: E402
from app.db.session import engine, session_scope  # noqa: E402
from app.models import Campus, MapPoint, MapRoute, School  # noqa: E402
from app.services.map_service import estimate_route  # noqa: E402

# 底图原始尺寸（像素）
IMG_W = 1080.0
IMG_H = 644.0

# 底图中心与经度跨度：中心取校区中心，跨度决定图上一像素对应多少米
CENTER_LNG = 118.9502
CENTER_LAT = 32.1156
SPAN_LNG = 0.0105
SPAN_LAT = SPAN_LNG * IMG_H / IMG_W

# 点位名 -> 底图像素坐标（x, y），原点在图片左上角
PIXELS: dict[str, tuple[float, float]] = {
    "南门新生接待总站": (745, 625),
    "计算机楼 A 座": (795, 400),
    "机械楼 B 座": (845, 428),
    "经管楼": (548, 535),
    "启明苑 1 号楼": (205, 215),
    "明德苑 3 号楼": (238, 418),
    "第一食堂": (152, 268),
    "图书馆": (700, 282),
    "校医院": (258, 302),
    "体育馆": (300, 350),
    "学生事务一站式大厅": (140, 190),
    "地下停车场 P2": (590, 350),
}

# 路线途经点的别名：图上没有单独标注，就近挂到可信建筑
ALIASES: dict[str, tuple[float, float]] = {
    "喷泉广场": (590, 350),
    "第一食堂站": (152, 268),
}


def pixel_to_lnglat(x: float, y: float, bounds: dict[str, float]) -> tuple[float, float]:
    lng = bounds["min_lng"] + x / IMG_W * (bounds["max_lng"] - bounds["min_lng"])
    lat = bounds["max_lat"] - y / IMG_H * (bounds["max_lat"] - bounds["min_lat"])
    return round(lng, 6), round(lat, 6)


def default_bounds() -> dict[str, float]:
    half_lng = SPAN_LNG / 2
    half_lat = SPAN_LAT / 2
    return {
        "min_lng": round(CENTER_LNG - half_lng, 6),
        "max_lng": round(CENTER_LNG + half_lng, 6),
        "min_lat": round(CENTER_LAT - half_lat, 6),
        "max_lat": round(CENTER_LAT + half_lat, 6),
    }


async def align(school_name: str, campus_name: str, image: str) -> int:
    bounds = default_bounds()
    pixel_map: dict[str, tuple[float, float]] = {**PIXELS, **ALIASES}

    # 老库可能还没有底图边界列，先补齐再写
    async with engine.begin() as conn:
        await ensure_columns(conn)

    async with session_scope() as db:
        school = (
            await db.execute(select(School).where(School.name == school_name))
        ).scalar_one_or_none()
        if school is None:
            print(f"找不到学校：{school_name}")
            return 1

        campus = (
            await db.execute(
                select(Campus).where(
                    Campus.school_id == school.id, Campus.name == campus_name
                )
            )
        ).scalar_one_or_none()
        if campus is None:
            print(f"找不到校区：{school_name} / {campus_name}")
            return 1

        campus.base_map_image = image
        campus.map_min_lng = bounds["min_lng"]
        campus.map_min_lat = bounds["min_lat"]
        campus.map_max_lng = bounds["max_lng"]
        campus.map_max_lat = bounds["max_lat"]

        points = (
            await db.execute(
                select(MapPoint).where(
                    MapPoint.school_id == school.id, MapPoint.campus_id == campus.id
                )
            )
        ).scalars().all()

        moved = 0
        by_name: dict[str, MapPoint] = {}
        for point in points:
            by_name[point.name] = point
            pixel = PIXELS.get(point.name)
            if pixel is None:
                continue
            lng, lat = pixel_to_lnglat(pixel[0], pixel[1], bounds)
            point.longitude = lng
            point.latitude = lat
            moved += 1

        routes = (
            await db.execute(
                select(MapRoute).where(
                    MapRoute.school_id == school.id, MapRoute.campus_id == campus.id
                )
            )
        ).scalars().all()

        for route in routes:
            start = by_name.get(route.from_point.name) if route.from_point else None
            end = by_name.get(route.to_point.name) if route.to_point else None
            if start is None or end is None:
                continue

            waypoints: list[dict[str, Any]] = []
            for wp in route.waypoints or []:
                name = str(wp.get("name") or "")
                pixel = pixel_map.get(name)
                if pixel is None:
                    continue
                lng, lat = pixel_to_lnglat(pixel[0], pixel[1], bounds)
                waypoints.append({"name": name, "longitude": lng, "latitude": lat})

            result = estimate_route(
                (start.longitude, start.latitude),
                (end.longitude, end.latitude),
                waypoints,
                route.route_type,
            )
            route.waypoints = waypoints
            route.polyline = result["polyline"]
            route.distance_m = result["distance_m"]
            route.duration_min = result["duration_min"]

        print(f"校区：{school_name} / {campus_name}")
        print(f"底图：{image}")
        print(
            "覆盖范围：经度 {min_lng} ~ {max_lng}，纬度 {min_lat} ~ {max_lat}".format(**bounds)
        )
        print(f"点位重标：{moved} 个，路线重算：{len(routes)} 条")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="按手绘底图重标校区地图点位")
    parser.add_argument("--school", default="启明大学")
    parser.add_argument("--campus", default="仙林主校区")
    parser.add_argument("--image", default="/campus-map.jpg")
    args = parser.parse_args()
    return asyncio.run(align(args.school, args.campus, args.image))


if __name__ == "__main__":
    raise SystemExit(main())
