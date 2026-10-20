"""无需鉴权的公开接口：登录页学校信息、公告、FAQ、地图底图配置。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import NotFoundError
from app.db.session import get_db
from app.models import Campus, Faq, MapPoint, MapRoute, Notice, School, SystemConfig

router = APIRouter(prefix="/public", tags=["公开接口"])


@router.get("/school", summary="学校基础信息（登录页展示）")
async def public_school(db: AsyncSession = Depends(get_db)) -> dict:
    school = (await db.execute(select(School).order_by(School.created_at))).scalars().first()
    if school is None:
        raise NotFoundError("学校信息未初始化")
    campuses = (
        await db.execute(
            select(Campus).where(Campus.is_active.is_(True)).order_by(Campus.sort_order)
        )
    ).scalars().all()
    return {
        "name": school.name,
        "short_name": school.short_name,
        "logo_url": school.logo_url,
        "cover_url": school.cover_url,
        "intro": school.intro,
        "theme_color": school.theme_color,
        "welcome_text": school.welcome_text,
        "report_start": school.report_start,
        "report_end": school.report_end,
        "hotline": school.hotline or school.phone,
        "service_hours": school.service_hours,
        "campuses": [
            {
                "id": str(c.id), "name": c.name, "address": c.address,
                "longitude": c.longitude, "latitude": c.latitude, "is_main": c.is_main,
            }
            for c in campuses
        ],
    }


@router.get("/config", summary="前端所需公开配置")
async def public_config(db: AsyncSession = Depends(get_db)) -> dict:
    rows = (
        await db.execute(
            select(SystemConfig).where(SystemConfig.config_key.in_(("amap_js_key", "amap_security_code")))
        )
    ).scalars().all()
    values = {r.config_key: r.config_value for r in rows}
    return {
        "amap_js_key": values.get("amap_js_key") or settings.AMAP_JS_KEY,
        "amap_security_code": values.get("amap_security_code") or settings.AMAP_SECURITY_CODE,
        "map_enabled": bool(values.get("amap_js_key") or settings.AMAP_JS_KEY),
    }


@router.get("/notices", summary="公告列表")
async def public_notices(
    campus_id: uuid.UUID | None = Query(None),
    limit: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Notice).where(Notice.status == "published")
    if campus_id:
        stmt = stmt.where(or_(Notice.campus_id == campus_id, Notice.campus_id.is_(None)))
    rows = (
        await db.execute(stmt.order_by(Notice.is_top.desc(), Notice.published_at.desc()).limit(limit))
    ).scalars().all()
    return [
        {
            "id": str(n.id), "title": n.title, "summary": n.summary,
            "notice_type": n.notice_type, "is_top": n.is_top,
            "published_at": n.published_at.isoformat() if n.published_at else "",
        }
        for n in rows
    ]


@router.get("/notices/{notice_id}", summary="公告详情")
async def public_notice_detail(notice_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    notice = (
        await db.execute(select(Notice).where(Notice.id == notice_id))
    ).scalar_one_or_none()
    if notice is None:
        raise NotFoundError("公告不存在")
    notice.view_count = (notice.view_count or 0) + 1
    await db.commit()
    return {
        "id": str(notice.id), "title": notice.title, "content": notice.content,
        "summary": notice.summary, "notice_type": notice.notice_type,
        "published_at": notice.published_at.isoformat() if notice.published_at else "",
        "author_name": notice.author_name,
    }


@router.get("/faqs", summary="常见问题")
async def public_faqs(
    campus_id: uuid.UUID | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Faq).where(Faq.is_active.is_(True))
    if campus_id:
        stmt = stmt.where(or_(Faq.campus_id == campus_id, Faq.campus_id.is_(None)))
    rows = (
        await db.execute(stmt.order_by(Faq.is_hot.desc(), Faq.sort_order).limit(limit))
    ).scalars().all()
    return [
        {
            "id": str(f.id), "question": f.question, "answer": f.answer,
            "category": f.category, "is_hot": f.is_hot,
        }
        for f in rows
    ]


@router.get("/map", summary="校园地图数据（点位与路线）")
async def public_map(campus_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> dict:
    campus = (
        await db.execute(select(Campus).where(Campus.id == campus_id))
    ).scalar_one_or_none()
    if campus is None:
        raise NotFoundError("校区不存在")
    points = (
        await db.execute(
            select(MapPoint)
            .where(MapPoint.campus_id == campus_id, MapPoint.is_public.is_(True))
            .order_by(MapPoint.sort_order)
        )
    ).scalars().all()
    routes = (
        await db.execute(
            select(MapRoute).where(MapRoute.campus_id == campus_id, MapRoute.is_active.is_(True))
        )
    ).scalars().all()
    return {
        "campus": {
            "id": str(campus.id), "name": campus.name, "address": campus.address,
            "longitude": campus.longitude, "latitude": campus.latitude,
            "zoom": campus.zoom, "guide_text": campus.guide_text,
            "base_map_image": campus.base_map_image,
        },
        "points": [
            {
                "id": str(p.id), "name": p.name, "category": p.category,
                "longitude": p.longitude, "latitude": p.latitude, "address": p.address,
                "description": p.description, "open_time": p.open_time,
                "phone": p.phone, "is_key_point": p.is_key_point, "tags": p.tags,
            }
            for p in points
        ],
        "routes": [
            {
                "id": str(r.id), "name": r.name, "route_type": r.route_type,
                "from_point_id": str(r.from_point_id) if r.from_point_id else None,
                "to_point_id": str(r.to_point_id) if r.to_point_id else None,
                "waypoints": r.waypoints, "polyline": r.polyline,
                "distance_m": r.distance_m, "duration_min": r.duration_min,
                "description": r.description, "steps": r.steps,
                "is_recommended": r.is_recommended,
                "from_point_name": r.from_point.name if r.from_point else "",
                "to_point_name": r.to_point.name if r.to_point else "",
            }
            for r in routes
        ],
    }
