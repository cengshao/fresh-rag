"""管理端—校园地图与路线配置（高德地图）。"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.admin.crud import build_crud_router
from app.core.config import settings
from app.core.deps import require_perms
from app.core.exceptions import NotFoundError, ValidationError
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import Campus, MapPoint, MapRoute, SystemConfig, User
from app.schemas.map import (
    AmapConfigOut,
    AmapConfigUpdate,
    MapPointCreate,
    MapPointMoveIn,
    MapPointMoveOut,
    MapPointOut,
    MapPointUpdate,
    MapRouteCreate,
    MapRouteOut,
    MapRouteUpdate,
)
from app.services.audit import log_action
from app.services.map_service import (
    point_in_campus,
    recalc_routes_for_point,
    refresh_route_geometry,
)

router = APIRouter(prefix="/map", tags=["管理端-地图配置"])

CONFIG_KEYS = {
    "amap_js_key": "高德 JS API Key（前端地图渲染）",
    "amap_security_code": "高德安全密钥 jscode",
    "amap_web_key": "高德 Web 服务 Key（后端算路）",
}


def _route_serializer(obj: MapRoute, data: MapRouteOut) -> None:
    data.from_point_name = obj.from_point.name if obj.from_point else ""
    data.to_point_name = obj.to_point.name if obj.to_point else ""


async def _validate_point(db: AsyncSession, data: dict[str, Any]) -> None:
    campus_id = data.get("campus_id")
    if not campus_id:
        return
    campus = (
        await db.execute(select(Campus).where(Campus.id == campus_id))
    ).scalar_one_or_none()
    if campus is None:
        raise ValidationError("校区不存在")
    lng, lat = data.get("longitude"), data.get("latitude")
    if lng is None or lat is None:
        return
    # 允许 5 公里误差，避免坐标系偏差（GCJ-02 / BD-09）导致误报
    if not point_in_campus(lng, lat, campus.longitude, campus.latitude, 5.0):
        raise ValidationError(
            f"点位距校区中心超过 5 公里，请检查经纬度（当前 {lng}, {lat}）"
        )


async def _point_after_update(
    db: AsyncSession, obj: MapPoint, data: dict[str, Any]
) -> None:
    """表单里改了经纬度，同样要重算关联路线，避免地图上与路线对不上。"""
    if "longitude" in data or "latitude" in data:
        await recalc_routes_for_point(db, obj)


async def _points_belong_to_campus(
    db: AsyncSession, campus_id: uuid.UUID | None, *point_ids: uuid.UUID | None
) -> None:
    if campus_id is None:
        return
    ids = {pid for pid in point_ids if pid is not None}
    if not ids:
        return
    found = set(
        (
            await db.execute(
                select(MapPoint.id).where(
                    MapPoint.id.in_(ids), MapPoint.campus_id == campus_id
                )
            )
        ).scalars().all()
    )
    if found != ids:
        raise ValidationError("起点或终点必须属于本校当前校区")


async def _validate_route(db: AsyncSession, data: dict[str, Any]) -> None:
    await _points_belong_to_campus(
        db, data.get("campus_id"), data.get("from_point_id"), data.get("to_point_id")
    )


async def _validate_route_update(
    db: AsyncSession, obj: MapRoute, data: dict[str, Any]
) -> None:
    await _points_belong_to_campus(
        db,
        data.get("campus_id", obj.campus_id),
        data.get("from_point_id", obj.from_point_id),
        data.get("to_point_id", obj.to_point_id),
    )


router.include_router(
    build_crud_router(
        model=MapPoint, out_schema=MapPointOut, create_schema=MapPointCreate,
        update_schema=MapPointUpdate, prefix="/points", tag="地图点位", module="map",
        perm_read="map:read", perm_write="map:write", search_fields=("name", "address", "description"),
        has_category=True, has_status=False, has_active=False, order_by=("sort_order", "asc"),
        before_save=_validate_point, after_update=_point_after_update, recycle=True,
    )
)

router.include_router(
    build_crud_router(
        model=MapRoute, out_schema=MapRouteOut, create_schema=MapRouteCreate,
        update_schema=MapRouteUpdate, prefix="/routes", tag="推荐路线", module="map",
        perm_read="map:read", perm_write="map:write", search_fields=("name", "description"),
        has_status=False, order_by=("sort_order", "asc"), serialize=_route_serializer,
        before_save=_validate_route, before_update=_validate_route_update, recycle=True,
    )
)


async def _get_config_value(db: AsyncSession, school_id: uuid.UUID, key: str) -> str:
    row = (
        await db.execute(
            select(SystemConfig).where(
                SystemConfig.school_id == school_id, SystemConfig.config_key == key
            )
        )
    ).scalars().first()
    return row.config_value if row else ""


async def _set_config_value(
    db: AsyncSession, school_id: uuid.UUID, key: str, value: str, is_secret: bool = False
) -> None:
    row = (
        await db.execute(
            select(SystemConfig).where(
                SystemConfig.school_id == school_id, SystemConfig.config_key == key
            )
        )
    ).scalars().first()
    if row is None:
        db.add(
            SystemConfig(
                school_id=school_id, config_key=key, config_value=value, group_name="map",
                description=CONFIG_KEYS.get(key, ""), is_secret=is_secret,
            )
        )
    else:
        row.config_value = value


@router.get("/amap-config", response_model=AmapConfigOut, summary="读取高德地图配置")
async def read_amap_config(
    _: User = Depends(require_perms("map:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    sid = tenant.school_id
    js_key = await _get_config_value(db, sid, "amap_js_key") or settings.AMAP_JS_KEY
    security = await _get_config_value(db, sid, "amap_security_code") or settings.AMAP_SECURITY_CODE
    web_key = await _get_config_value(db, sid, "amap_web_key") or settings.AMAP_WEB_KEY
    configured = bool(js_key)
    return AmapConfigOut(
        configured=configured,
        js_key=js_key,
        security_code=security,
        web_key_configured=bool(web_key),
        message="已配置，地图可视化标注可用" if configured else "未配置 Key，可先用坐标表格方式录入点位",
    )


@router.put("/amap-config", response_model=AmapConfigOut, summary="保存高德地图配置")
async def save_amap_config(
    payload: AmapConfigUpdate,
    request: Request,
    user: User = Depends(require_perms("map:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    sid = tenant.school_id
    await _set_config_value(db, sid, "amap_js_key", payload.js_key)
    await _set_config_value(db, sid, "amap_security_code", payload.security_code, True)
    if payload.web_key:
        await _set_config_value(db, sid, "amap_web_key", payload.web_key, True)
    await log_action(
        db, action="update", module="map", target="amap-config",
        user=user, request=request, school_id=sid,
    )
    await db.commit()
    return AmapConfigOut(
        configured=bool(payload.js_key), js_key=payload.js_key,
        security_code=payload.security_code, web_key_configured=bool(payload.web_key),
        message="配置已保存",
    )


@router.post("/routes/{route_id}/estimate", response_model=MapRouteOut, summary="按点位重算路线距离与折线")
async def estimate_route_distance(
    route_id: uuid.UUID,
    user: User = Depends(require_perms("map:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    route = (
        await db.execute(
            select(MapRoute).where(
                MapRoute.id == route_id, MapRoute.school_id == tenant.school_id
            )
        )
    ).scalar_one_or_none()
    if route is None:
        raise NotFoundError("路线不存在")
    if not route.from_point_id or not route.to_point_id:
        raise ValidationError("请先设置起点与终点")
    points = (
        await db.execute(
            select(MapPoint).where(
                MapPoint.id.in_([route.from_point_id, route.to_point_id]),
                MapPoint.school_id == tenant.school_id,
                MapPoint.campus_id == route.campus_id,
            )
        )
    ).scalars().all()
    lookup = {p.id: p for p in points}
    start, end = lookup.get(route.from_point_id), lookup.get(route.to_point_id)
    if start is None or end is None:
        raise ValidationError("起点或终点已被删除")
    refresh_route_geometry(route, start, end)
    await db.commit()
    await db.refresh(route)
    data = MapRouteOut.model_validate(route)
    _route_serializer(route, data)
    return data


@router.post(
    "/points/{point_id}/move",
    response_model=MapPointMoveOut,
    summary="拖拽移动点位并重算关联路线",
)
async def move_map_point(
    point_id: uuid.UUID,
    payload: MapPointMoveIn,
    request: Request,
    user: User = Depends(require_perms("map:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    if tenant.school_id is None:
        raise ValidationError("请先选择学校")
    point = (
        await db.execute(
            select(MapPoint).where(
                MapPoint.id == point_id, MapPoint.school_id == tenant.school_id
            )
        )
    ).scalar_one_or_none()
    if point is None:
        raise NotFoundError("点位不存在")

    campus = (
        await db.execute(select(Campus).where(Campus.id == point.campus_id))
    ).scalar_one_or_none()
    if campus is None:
        raise ValidationError("点位所属校区不存在")
    if not point_in_campus(
        payload.longitude, payload.latitude, campus.longitude, campus.latitude, 5.0
    ):
        raise ValidationError(
            f"点位距校区中心超过 5 公里，请检查经纬度"
            f"（当前 {payload.longitude}, {payload.latitude}）"
        )

    point.longitude = payload.longitude
    point.latitude = payload.latitude
    # 点位与路线必须一起变，否则地图上会出现“点已动、线没动”
    routes = await recalc_routes_for_point(db, point)

    await log_action(
        db, action="move", module="map", target=str(point.id),
        detail={
            "longitude": payload.longitude,
            "latitude": payload.latitude,
            "routes": [str(route.id) for route in routes],
        },
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()

    # commit 后重新查询，确保服务端生成的时间戳与关联点位已加载
    refreshed_point = (
        await db.execute(select(MapPoint).where(MapPoint.id == point.id))
    ).scalar_one()
    refreshed_routes = (
        (
            await db.execute(
                select(MapRoute).where(MapRoute.id.in_([route.id for route in routes]))
            )
        ).scalars().all()
        if routes
        else []
    )

    route_payload: list[MapRouteOut] = []
    for route in refreshed_routes:
        data = MapRouteOut.model_validate(route)
        _route_serializer(route, data)
        route_payload.append(data)
    return MapPointMoveOut(
        point=MapPointOut.model_validate(refreshed_point), routes=route_payload
    )


@router.get("/summary", summary="地图配置概览")
async def map_summary(
    campus_id: uuid.UUID | None = None,
    _: User = Depends(require_perms("map:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    campus_id = tenant.require_campus(campus_id)
    points = (
        await db.execute(
            select(MapPoint).where(
                MapPoint.school_id == tenant.school_id, MapPoint.campus_id == campus_id
            )
        )
    ).scalars().all()
    routes = (
        await db.execute(
            select(MapRoute).where(
                MapRoute.school_id == tenant.school_id, MapRoute.campus_id == campus_id
            )
        )
    ).scalars().all()
    categories: dict[str, int] = {}
    for p in points:
        categories[p.category] = categories.get(p.category, 0) + 1
    return {
        "point_count": len(points),
        "route_count": len(routes),
        "recommended_route_count": sum(1 for r in routes if r.is_recommended),
        "categories": categories,
    }
