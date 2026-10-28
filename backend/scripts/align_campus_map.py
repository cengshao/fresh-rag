"""把校区手绘底图与地图点位严格对齐。

思路：手绘平面图没有地理坐标，只能取两个（或更多）已知地物做定标。
脚本内置若干学校的像素标注表：把图片覆盖的经纬度矩形写入校区的
``map_min/max_lng/lat``，并按同一矩形反算点位经纬度，使管理端与 H5 端渲染出的
点位正好落在对应建筑上。

用法（在仓库根目录执行）：

    backend/.venv/Scripts/python.exe backend/scripts/align_campus_map.py
    backend/.venv/Scripts/python.exe backend/scripts/align_campus_map.py --preset qztc

换图或换校区时，在 ``PRESETS`` 里新增/修改像素坐标（以图片原始像素为准）、
中心点与经纬度跨度即可。脚本可重复执行，结果幂等。
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass, field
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


@dataclass(frozen=True)
class MapPreset:
    """一套底图定标参数：图片、地理范围与图上像素坐标。"""

    school: str
    campus: str
    image: str
    img_w: float
    img_h: float
    center_lng: float
    center_lat: float
    span_lng: float
    span_lat: float
    # 点位名 -> 底图像素坐标（x, y），原点在图片左上角
    pixels: dict[str, tuple[float, float]] = field(default_factory=dict)
    # 路线途经点别名：图上没有单独标注，就近挂到可信建筑
    aliases: dict[str, tuple[float, float]] = field(default_factory=dict)

    def bounds(self) -> dict[str, float]:
        half_lng = self.span_lng / 2
        half_lat = self.span_lat / 2
        return {
            "min_lng": round(self.center_lng - half_lng, 6),
            "max_lng": round(self.center_lng + half_lng, 6),
            "min_lat": round(self.center_lat - half_lat, 6),
            "max_lat": round(self.center_lat + half_lat, 6),
        }

    def pixel_to_lnglat(self, x: float, y: float, bounds: dict[str, float]) -> tuple[float, float]:
        lng = bounds["min_lng"] + x / self.img_w * (bounds["max_lng"] - bounds["min_lng"])
        lat = bounds["max_lat"] - y / self.img_h * (bounds["max_lat"] - bounds["min_lat"])
        return round(lng, 6), round(lat, 6)


# ---------------------------------------------------------------- 启明大学演示校
# 底图原始尺寸（像素）
QIMING_IMG_W = 1080.0
QIMING_IMG_H = 644.0

# 底图中心与经度跨度：中心取校区中心，跨度决定图上一像素对应多少米
QIMING_CENTER_LNG = 118.9502
QIMING_CENTER_LAT = 32.1156
QIMING_SPAN_LNG = 0.0105

QIMING_PIXELS: dict[str, tuple[float, float]] = {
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

QIMING_ALIASES: dict[str, tuple[float, float]] = {
    "喷泉广场": (590, 350),
    "第一食堂站": (152, 268),
}


# ---------------------------------------------------------------- 泉州师范学院
# 「漫绘泉师」手绘地图（800×615），主校区约 1170m × 900m
QZTC_IMG_W = 800.0
QZTC_IMG_H = 615.0
QZTC_CENTER_LNG = 118.618
QZTC_CENTER_LAT = 24.873
# 1° 经度 ≈ 101.4km，1° 纬度 ≈ 110.9km（北纬 24.9°）
QZTC_SPAN_LNG = 1170.0 / 101400.0
QZTC_SPAN_LAT = 900.0 / 110900.0

# 像素坐标取自图上建筑标签：正大门、荣茂大楼、俊秀图书馆、一二餐厅、
# 教师公寓、学生公寓A区
QZTC_PIXELS: dict[str, tuple[float, float]] = {
    "正大门（迎新主入口）": (355, 570),
    "新生报到大厅": (374, 446),
    "泉师图书馆": (548, 312),
    "第一学生食堂": (118, 318),
    "校医院": (282, 290),
    "泉师学生公寓区": (310, 228),
}

# 兼容旧点位名：改名前导入的库仍能被重标
QZTC_ALIASES: dict[str, tuple[float, float]] = {
    "泉师东门（迎新主入口）": (355, 570),
}


PRESETS: dict[str, MapPreset] = {
    "qiming": MapPreset(
        school="启明大学",
        campus="仙林主校区",
        image="/campus-map.jpg",
        img_w=QIMING_IMG_W,
        img_h=QIMING_IMG_H,
        center_lng=QIMING_CENTER_LNG,
        center_lat=QIMING_CENTER_LAT,
        span_lng=QIMING_SPAN_LNG,
        span_lat=QIMING_SPAN_LNG * QIMING_IMG_H / QIMING_IMG_W,
        pixels=QIMING_PIXELS,
        aliases=QIMING_ALIASES,
    ),
    "qztc": MapPreset(
        school="泉州师范学院",
        campus="主校区",
        image="/qztc-campus-map.jpg",
        img_w=QZTC_IMG_W,
        img_h=QZTC_IMG_H,
        center_lng=QZTC_CENTER_LNG,
        center_lat=QZTC_CENTER_LAT,
        span_lng=QZTC_SPAN_LNG,
        span_lat=QZTC_SPAN_LAT,
        pixels=QZTC_PIXELS,
        aliases=QZTC_ALIASES,
    ),
}


async def align(preset: MapPreset, school_name: str, campus_name: str, image: str) -> int:
    bounds = preset.bounds()
    pixel_map: dict[str, tuple[float, float]] = {**preset.pixels, **preset.aliases}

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
        # 脚本写入的边界就是按当前图片校准的，避免管理端误报“待校准”
        campus.map_calibrated_image = image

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
            pixel = pixel_map.get(point.name)
            if pixel is None:
                continue
            lng, lat = preset.pixel_to_lnglat(pixel[0], pixel[1], bounds)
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
                lng, lat = preset.pixel_to_lnglat(pixel[0], pixel[1], bounds)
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
    parser.add_argument("--preset", choices=sorted(PRESETS), default="qiming")
    parser.add_argument("--school", default=None)
    parser.add_argument("--campus", default=None)
    parser.add_argument("--image", default=None)
    args = parser.parse_args()

    preset = PRESETS[args.preset]
    return asyncio.run(
        align(
            preset,
            args.school or preset.school,
            args.campus or preset.campus,
            args.image or preset.image,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
