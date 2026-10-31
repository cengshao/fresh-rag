"""无需鉴权的公开接口：学校选择、登录页信息、公告、FAQ、地图。

多校场景下所有接口都必须显式按学校隔离：学校列表只返回启用中的学校，
学校详情、公告、FAQ、地图 Key 一律按 ``school_id`` 过滤，避免串校。
"""

from __future__ import annotations

import re
import time
import uuid

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import NotFoundError
from app.core.policies import USABLE_SCHOOL_STATUS
from app.db.session import get_db
from app.models import Campus, Faq, MapPoint, MapRoute, Notice, School, SystemConfig
from app.services.files import guess_media_type, resolve_upload_path

router = APIRouter(prefix="/public", tags=["公开接口"])

PUBLIC_STATUS = USABLE_SCHOOL_STATUS


# 选校页是全站最高频的公开接口，报到当天会被反复刷新。
# 30 秒进程内缓存：建校/改校后最多延迟半分钟生效，换取并发下不重复打库。
_SCHOOLS_CACHE: dict[str, tuple[float, list[dict]]] = {}
_SCHOOLS_TTL = 30.0
_SCHOOLS_CACHE_MAX = 256


def _cache_put(key: str, payload: list[dict]) -> None:
    """有界缓存：避免公网用不同搜索词把进程内存撑大。"""
    if len(_SCHOOLS_CACHE) >= _SCHOOLS_CACHE_MAX and key not in _SCHOOLS_CACHE:
        oldest = min(_SCHOOLS_CACHE.items(), key=lambda kv: kv[1][0])[0]
        _SCHOOLS_CACHE.pop(oldest, None)
    _SCHOOLS_CACHE[key] = (time.time(), payload)


# 公告详情是公开 GET，若每次访问都写库会被刷新放大。
# 同一 IP 在窗口期内只计一次浏览，同时把自增改成单条原子 UPDATE。
_VIEW_DEDUP: dict[tuple[uuid.UUID, str], float] = {}
_VIEW_DEDUP_TTL = 600.0
_VIEW_DEDUP_MAX = 4096


def _count_view(notice_id: uuid.UUID, client_ip: str) -> bool:
    """返回是否应当计数；窗口期内重复访问返回 False。"""
    key = (notice_id, client_ip)
    now = time.time()
    seen = _VIEW_DEDUP.get(key)
    if seen is not None and now - seen < _VIEW_DEDUP_TTL:
        return False
    if len(_VIEW_DEDUP) >= _VIEW_DEDUP_MAX:
        for old_key, ts in list(_VIEW_DEDUP.items()):
            if now - ts >= _VIEW_DEDUP_TTL:
                _VIEW_DEDUP.pop(old_key, None)
        if len(_VIEW_DEDUP) >= _VIEW_DEDUP_MAX:
            oldest = min(_VIEW_DEDUP.items(), key=lambda kv: kv[1])[0]
            _VIEW_DEDUP.pop(oldest, None)
    _VIEW_DEDUP[key] = now
    return True


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",", 1)[0].strip()[:64]
    return (request.client.host if request.client else "") or "-"


@router.get("/schools", summary="学校列表（H5 选校、登录页用）")
async def public_schools(
    q: str | None = Query(None, description="按校名/简称/代码搜索"),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    cache_key = f"{q or ''}:{limit}"
    cached = _SCHOOLS_CACHE.get(cache_key)
    if cached and time.time() - cached[0] < _SCHOOLS_TTL:
        return cached[1]
    stmt = select(School).where(School.status.in_(PUBLIC_STATUS))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(School.name.ilike(like), School.short_name.ilike(like), School.code.ilike(like))
        )
    schools = (await db.execute(stmt.order_by(School.name).limit(limit))).scalars().all()

    counts: dict[uuid.UUID, int] = {}
    for school_id, count in (
        await db.execute(
            select(Campus.school_id, func.count())
            .where(Campus.is_active.is_(True))
            .group_by(Campus.school_id)
        )
    ).all():
        counts[school_id] = int(count)
    payload = [
        {
            "id": str(s.id),
            "name": s.name,
            "short_name": s.short_name,
            "code": s.code,
            "logo_url": s.logo_url,
            "theme_color": s.theme_color,
            "status": s.status,
            "campus_count": int(counts.get(s.id, 0)),
        }
        for s in schools
    ]
    _cache_put(cache_key, payload)
    return payload


async def _resolve_school(db: AsyncSession, school_id: uuid.UUID | None) -> School:
    stmt = select(School)
    if school_id is not None:
        stmt = stmt.where(School.id == school_id)
    else:
        # 兼容单校部署：未传 school_id 时取唯一可用学校，多校时必须显式指定
        schools = (
            await db.execute(stmt.where(School.status.in_(PUBLIC_STATUS)).limit(2))
        ).scalars().all()
        if len(schools) != 1:
            raise NotFoundError("请指定学校")
        return schools[0]
    school = (await db.execute(stmt)).scalar_one_or_none()
    if school is None or school.status not in PUBLIC_STATUS:
        raise NotFoundError("学校不存在或已停用")
    return school


@router.get("/school", summary="学校基础信息（登录页展示）")
async def public_school(
    school_id: uuid.UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    school = await _resolve_school(db, school_id)
    campuses = (
        await db.execute(
            select(Campus)
            .where(Campus.school_id == school.id, Campus.is_active.is_(True))
            .order_by(Campus.sort_order)
        )
    ).scalars().all()
    return {
        "id": str(school.id),
        "name": school.name,
        "short_name": school.short_name,
        "code": school.code,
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


@router.get("/consent", summary="个人信息处理告知全文")
async def public_consent(
    school_id: uuid.UUID | None = Query(None, description="读取指定学校的定制版本"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from app.core.policies import consent_payload

    content: str | None = None
    version: str | None = None
    if school_id:
        rows = (
            await db.execute(
                select(SystemConfig).where(
                    SystemConfig.school_id == school_id,
                    SystemConfig.config_key.in_(("privacy_policy", "privacy_policy_version")),
                )
            )
        ).scalars().all()
        values = {r.config_key: r.config_value for r in rows}
        content = values.get("privacy_policy") or None
        version = values.get("privacy_policy_version") or None
    return consent_payload(content, version)


@router.get("/config", summary="前端所需公开配置")
async def public_config(
    school_id: uuid.UUID | None = Query(None),
    campus_id: uuid.UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    school = await _resolve_school(db, school_id)
    stmt = select(SystemConfig).where(
        SystemConfig.school_id == school.id,
        SystemConfig.config_key.in_(("amap_js_key", "amap_security_code")),
    )
    rows = (await db.execute(stmt)).scalars().all()
    values = {r.config_key: r.config_value for r in rows}

    campus_key = ""
    if campus_id is not None:
        campus = (
            await db.execute(
                select(Campus).where(Campus.id == campus_id, Campus.school_id == school.id)
            )
        ).scalar_one_or_none()
        campus_key = campus.map_key if campus else ""

    js_key = values.get("amap_js_key") or campus_key or settings.AMAP_JS_KEY
    return {
        "amap_js_key": js_key,
        "amap_security_code": values.get("amap_security_code") or settings.AMAP_SECURITY_CODE,
        "map_enabled": bool(js_key),
        "theme_color": school.theme_color,
        "school_name": school.name,
    }


@router.get("/notices", summary="公告列表")
async def public_notices(
    school_id: uuid.UUID | None = Query(None),
    campus_id: uuid.UUID | None = Query(None),
    limit: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    school = await _resolve_school(db, school_id)
    # 本校公告 + 平台公告（school_id 为空）一起返回
    stmt = select(Notice).where(
        or_(Notice.school_id == school.id, Notice.school_id.is_(None)),
        Notice.status == "published",
    )
    if campus_id:
        stmt = stmt.where(or_(Notice.campus_id == campus_id, Notice.campus_id.is_(None)))
    rows = (
        await db.execute(
            stmt.order_by(Notice.is_top.desc(), Notice.published_at.desc()).limit(limit)
        )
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
async def public_notice_detail(
    request: Request,
    notice_id: uuid.UUID,
    school_id: uuid.UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """必须带学校上下文：否则拿到任意 UUID 就能读他校公告。

    不带 ``school_id`` 时只返回平台级公告（``school_id IS NULL``）。
    """
    stmt = select(Notice).where(Notice.id == notice_id, Notice.status == "published")
    if school_id is not None:
        stmt = stmt.where(or_(Notice.school_id == school_id, Notice.school_id.is_(None)))
    else:
        stmt = stmt.where(Notice.school_id.is_(None))
    notice = (await db.execute(stmt)).scalar_one_or_none()
    if notice is None:
        raise NotFoundError("公告不存在")
    if _count_view(notice_id, _client_ip(request)):
        await db.execute(
            update(Notice)
            .where(Notice.id == notice_id)
            .values(view_count=Notice.view_count + 1)
        )
        await db.commit()
    return {
        "id": str(notice.id), "title": notice.title, "content": notice.content,
        "summary": notice.summary, "notice_type": notice.notice_type,
        "published_at": notice.published_at.isoformat() if notice.published_at else "",
        "author_name": notice.author_name,
    }


@router.get("/faqs", summary="常见问题")
async def public_faqs(
    school_id: uuid.UUID | None = Query(None),
    campus_id: uuid.UUID | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    school = await _resolve_school(db, school_id)
    stmt = select(Faq).where(Faq.school_id == school.id, Faq.is_active.is_(True))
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
async def public_map(
    campus_id: uuid.UUID | None = Query(None),
    school_id: uuid.UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    school = await _resolve_school(db, school_id)
    if campus_id is None:
        campus = (
            await db.execute(
                select(Campus)
                .where(Campus.school_id == school.id, Campus.is_active.is_(True))
                .order_by(Campus.sort_order)
                .limit(1)
            )
        ).scalar_one_or_none()
    else:
        campus = (
            await db.execute(
                select(Campus).where(Campus.id == campus_id, Campus.school_id == school.id)
            )
        ).scalar_one_or_none()
    if campus is None:
        raise NotFoundError("校区不存在")

    points = (
        await db.execute(
            select(MapPoint)
            .where(
                MapPoint.school_id == school.id,
                MapPoint.campus_id == campus.id,
                MapPoint.is_public.is_(True),
            )
            .order_by(MapPoint.sort_order)
        )
    ).scalars().all()
    routes = (
        await db.execute(
            select(MapRoute).where(
                MapRoute.school_id == school.id,
                MapRoute.campus_id == campus.id,
                MapRoute.is_active.is_(True),
            )
        )
    ).scalars().all()
    return {
        "campus": {
            "id": str(campus.id), "name": campus.name, "address": campus.address,
            "longitude": campus.longitude, "latitude": campus.latitude,
            "zoom": campus.zoom, "guide_text": campus.guide_text,
            "base_map_image": campus.base_map_image,
            "map_bounds": (
                {
                    "min_lng": campus.map_min_lng,
                    "min_lat": campus.map_min_lat,
                    "max_lng": campus.map_max_lng,
                    "max_lat": campus.map_max_lat,
                }
                if None
                not in (
                    campus.map_min_lng,
                    campus.map_min_lat,
                    campus.map_max_lng,
                    campus.map_max_lat,
                )
                else None
            ),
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


# 品牌图片（校徽/封面/底图）本身就是公开素材，URL 由上传接口随机生成，
# 因此这里不要求令牌；但必须严格限制文件名格式，避免读到上传目录里的其他文件。
_BRANDING_FILENAME = re.compile(r"^[0-9a-f]{32}\.(?:jpg|jpeg|png|webp)$")


@router.get("/branding/{school_id}/{filename}", summary="学校品牌图片（校徽/封面/底图）")
async def public_branding_asset(school_id: uuid.UUID, filename: str):
    if not _BRANDING_FILENAME.fullmatch(filename):
        raise NotFoundError("图片不存在")
    path = resolve_upload_path(f"branding/{school_id}/{filename}")
    if path is None or not path.is_file():
        raise NotFoundError("图片不存在")
    return FileResponse(
        path,
        media_type=guess_media_type(path, "application/octet-stream"),
        filename=filename,
        content_disposition_type="inline",
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )
