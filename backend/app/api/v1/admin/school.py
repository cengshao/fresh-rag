"""管理端—学校信息与组织架构配置（全部作用于「当前学校」）。"""

from __future__ import annotations

import math
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.admin.crud import build_crud_router
from app.core.deps import require_perms
from app.core.exceptions import NotFoundError, ValidationError
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import (
    Campus,
    CheckinPoint,
    Department,
    DormBuilding,
    Major,
    Student,
    User,
)
from app.schemas.school import (
    CampusCreate,
    CampusMapBoundsIn,
    CampusOut,
    CampusUpdate,
    CheckinPointCreate,
    CheckinPointOut,
    CheckinPointUpdate,
    DepartmentCreate,
    DepartmentOut,
    DepartmentUpdate,
    DormCreate,
    DormOut,
    DormUpdate,
    MajorCreate,
    MajorOut,
    MajorUpdate,
    SchoolOut,
    SchoolUpdate,
)
from app.services.audit import log_action

router = APIRouter(prefix="/school", tags=["管理端-学校配置"])


@router.get("", response_model=SchoolOut, summary="获取当前学校基本信息")
async def read_school(
    _: User = Depends(require_perms("school:read")),
    tenant: TenantContext = Depends(get_tenant),
):
    if tenant.school is None:
        raise NotFoundError("尚未选择学校")
    return tenant.school


@router.put("", response_model=SchoolOut, summary="更新当前学校基本信息")
async def update_school(
    payload: SchoolUpdate,
    request: Request,
    user: User = Depends(require_perms("school:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    school = tenant.school
    if school is None:
        raise NotFoundError("尚未选择学校")
    data = payload.model_dump(exclude_unset=True)
    # 停用/归档属于平台操作，学校管理员不能自行改状态
    if not tenant.is_platform_admin:
        data.pop("status", None)
    for k, v in data.items():
        setattr(school, k, v)
    await log_action(
        db, action="update", module="school", target=school.name,
        detail={"fields": list(data.keys())}, user=user, request=request,
        school_id=tenant.school_id, school_name=school.name,
    )
    await db.commit()
    await db.refresh(school)
    return school


@router.get("/overview", summary="配置总览（各配置项数量）")
async def overview(
    campus_id: uuid.UUID | None = None,
    _: User = Depends(require_perms("school:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    campus_id = tenant.require_campus(campus_id)
    sid = tenant.school_id

    async def count(model, campus_scoped: bool = True):
        stmt = select(func.count()).select_from(model).where(model.school_id == sid)
        if campus_id and campus_scoped:
            stmt = stmt.where(model.campus_id == campus_id)
        return int((await db.execute(stmt)).scalar_one())

    major_stmt = (
        select(func.count())
        .select_from(Major)
        .join(Department, Department.id == Major.department_id)
        .where(Department.school_id == sid)
    )
    if campus_id:
        major_stmt = major_stmt.where(Department.campus_id == campus_id)

    return {
        "campus_count": await count(Campus, campus_scoped=False),
        "department_count": await count(Department),
        "major_count": int((await db.execute(major_stmt)).scalar_one()),
        "dorm_count": await count(DormBuilding),
        "checkin_point_count": await count(CheckinPoint),
        "student_count": await count(Student),
    }


# ---------------- 底图校准 ----------------
_BOUND_FIELDS = ("map_min_lng", "map_min_lat", "map_max_lng", "map_max_lat")


def _has_map_bounds(campus: Campus) -> bool:
    return all(getattr(campus, field) is not None for field in _BOUND_FIELDS)


def _bounds_snapshot(campus: Campus, image: str) -> dict[str, Any]:
    snapshot: dict[str, Any] = {"image": image}
    for field in _BOUND_FIELDS:
        # 去掉 map_ 前缀：{"min_lng": ..., "max_lat": ...}
        snapshot[field.removeprefix("map_")] = getattr(campus, field)
    return snapshot


def _validate_map_bounds(payload: CampusMapBoundsIn) -> None:
    values = (payload.min_lng, payload.min_lat, payload.max_lng, payload.max_lat)
    if not all(math.isfinite(value) for value in values):
        raise ValidationError("底图范围必须是有效数字")
    if payload.min_lng >= payload.max_lng:
        raise ValidationError("西边界经度必须小于东边界经度")
    if payload.min_lat >= payload.max_lat:
        raise ValidationError("南边界纬度必须小于北边界纬度")
    if payload.max_lng - payload.min_lng > 1 or payload.max_lat - payload.min_lat > 1:
        raise ValidationError("底图覆盖范围超过 1 度，请确认两个参考点的经纬度是否填错")
    if payload.max_lng - payload.min_lng < 1e-6 or payload.max_lat - payload.min_lat < 1e-6:
        raise ValidationError("两个参考点太近，请在底图上选择相距更远的两个位置")


async def _map_campus(
    db: AsyncSession, tenant: TenantContext, campus_id: uuid.UUID
) -> Campus:
    if tenant.school_id is None:
        raise ValidationError("请先选择学校")
    scoped_id = tenant.require_campus(campus_id)
    campus = (
        await db.execute(
            select(Campus).where(
                Campus.id == scoped_id, Campus.school_id == tenant.school_id
            )
        )
    ).scalar_one_or_none()
    if campus is None:
        raise NotFoundError("校区不存在")
    return campus


async def _campus_before_update(
    _db: AsyncSession, obj: Campus, data: dict[str, Any]
) -> None:
    """底图被更换时打上“旧边界属于旧图”的标记，触发前端待校准提示。"""
    if "base_map_image" not in data:
        return
    new_image = str(data.get("base_map_image") or "").strip()
    old_image = str(obj.base_map_image or "").strip()
    if new_image == old_image:
        return

    # 换图同时真的改了四个边界，才视为一次显式校准。
    # 注意：校区表单回显会把旧边界一起提交，不能只看字段是否存在。
    bounds_changed = any(
        data.get(field) is not None and data.get(field) != getattr(obj, field)
        for field in _BOUND_FIELDS
    )
    if new_image and bounds_changed and all(
        data.get(field) is not None for field in _BOUND_FIELDS
    ):
        obj.map_calibrated_image = new_image
        return

    if not new_image:
        # 清空底图：保留标记与边界，重新上传原图时仍可复用
        return

    if old_image:
        # 只补空标记，避免覆盖“边界属于别的图”的既有信息
        if not str(obj.map_calibrated_image or "").strip():
            obj.map_calibrated_image = old_image
        return

    # 之前根本没有底图，旧边界不可能针对新图校准过，清空以免误判
    obj.map_calibrated_image = ""
    if _has_map_bounds(obj):
        for field in _BOUND_FIELDS:
            setattr(obj, field, None)


@router.put(
    "/campuses/{campus_id}/map-bounds",
    response_model=CampusOut,
    summary="保存底图校准范围",
)
async def save_map_bounds(
    campus_id: uuid.UUID,
    payload: CampusMapBoundsIn,
    request: Request,
    user: User = Depends(require_perms("campus:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    campus = await _map_campus(db, tenant, campus_id)
    image = str(campus.base_map_image or "").strip()
    if not image:
        raise ValidationError("请先在校区信息中上传底图，再使用底图校准")
    _validate_map_bounds(payload)

    # 先快照旧边界，再写入新边界，保证快照与图片对应，可一键还原
    if _has_map_bounds(campus):
        previous_image = str(campus.map_calibrated_image or image)
        campus.map_prev_bounds = _bounds_snapshot(campus, previous_image)

    campus.map_min_lng = payload.min_lng
    campus.map_min_lat = payload.min_lat
    campus.map_max_lng = payload.max_lng
    campus.map_max_lat = payload.max_lat
    campus.map_calibrated_image = image

    await log_action(
        db, action="update", module="campus", target=f"{campus.id}:map-bounds",
        detail={
            "image": image,
            "min_lng": payload.min_lng, "min_lat": payload.min_lat,
            "max_lng": payload.max_lng, "max_lat": payload.max_lat,
        },
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    await db.refresh(campus)
    return CampusOut.model_validate(campus)


@router.post(
    "/campuses/{campus_id}/map-bounds/restore",
    response_model=CampusOut,
    summary="还原上一次底图校准",
)
async def restore_map_bounds(
    campus_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_perms("campus:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    campus = await _map_campus(db, tenant, campus_id)
    image = str(campus.base_map_image or "").strip()
    if not image:
        raise ValidationError("当前校区还没有底图，无法还原校准")

    previous: Any = campus.map_prev_bounds
    if not isinstance(previous, dict):
        raise ValidationError("没有可还原的上一次校准记录")
    if str(previous.get("image") or "").strip() != image:
        raise ValidationError("上一次校准属于另一张底图，不能还原；请重新校准当前底图")

    try:
        restored = CampusMapBoundsIn(
            min_lng=float(previous["min_lng"]),
            min_lat=float(previous["min_lat"]),
            max_lng=float(previous["max_lng"]),
            max_lat=float(previous["max_lat"]),
        )
    except (KeyError, TypeError, ValueError):
        raise ValidationError("上一次校准记录已损坏，请重新校准") from None
    _validate_map_bounds(restored)

    # 交换当前与上一次：还原本身也能再撤销
    current = _bounds_snapshot(campus, image) if _has_map_bounds(campus) else None
    campus.map_min_lng = restored.min_lng
    campus.map_min_lat = restored.min_lat
    campus.map_max_lng = restored.max_lng
    campus.map_max_lat = restored.max_lat
    campus.map_calibrated_image = image
    campus.map_prev_bounds = current

    await log_action(
        db, action="restore", module="campus", target=f"{campus.id}:map-bounds",
        detail={
            "image": image,
            "min_lng": restored.min_lng, "min_lat": restored.min_lat,
            "max_lng": restored.max_lng, "max_lat": restored.max_lat,
        },
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    await db.refresh(campus)
    return CampusOut.model_validate(campus)


# ---------------- 组织架构 ----------------
def _dept_serializer(obj: Department, data: DepartmentOut) -> None:
    data.major_count = len(obj.majors or [])


def _dorm_serializer(obj: DormBuilding, data: DormOut) -> None:
    data.checkin_point_name = obj.checkin_point.name if obj.checkin_point else ""


def _major_serializer(obj: Major, data: MajorOut) -> None:
    data.department_name = obj.department.name if obj.department else ""


router.include_router(
    build_crud_router(
        model=Campus, out_schema=CampusOut, create_schema=CampusCreate, update_schema=CampusUpdate,
        prefix="/campuses", tag="校区管理", module="campus", perm_read="campus:read",
        perm_write="campus:write", campus_scoped=False, order_by=("sort_order", "asc"),
        has_status=False, before_update=_campus_before_update,
    )
)

router.include_router(
    build_crud_router(
        model=Department, out_schema=DepartmentOut, create_schema=DepartmentCreate,
        update_schema=DepartmentUpdate, prefix="/departments", tag="院系管理", module="org",
        perm_read="org:read", perm_write="org:write", search_fields=("name", "code"),
        serialize=_dept_serializer, has_status=False,
    )
)

router.include_router(
    build_crud_router(
        model=Major, out_schema=MajorOut, create_schema=MajorCreate, update_schema=MajorUpdate,
        prefix="/majors", tag="专业管理", module="org", perm_read="org:read", perm_write="org:write",
        search_fields=("name", "code"), parent_field="department_id", campus_scoped=False,
        serialize=_major_serializer, has_status=False,
        tenant_school_field=None, tenant_parent=("department_id", Department),
    )
)

router.include_router(
    build_crud_router(
        model=DormBuilding, out_schema=DormOut, create_schema=DormCreate, update_schema=DormUpdate,
        prefix="/dorms", tag="宿舍楼管理", module="dorm", perm_read="dorm:read",
        perm_write="dorm:write", search_fields=("name", "code"), serialize=_dorm_serializer,
        has_status=False, has_active=False,
    )
)

router.include_router(
    build_crud_router(
        model=CheckinPoint, out_schema=CheckinPointOut, create_schema=CheckinPointCreate,
        update_schema=CheckinPointUpdate, prefix="/checkin-points", tag="报到点管理",
        module="org", perm_read="org:read", perm_write="org:write",
        search_fields=("name", "code", "address"), has_status=False,
    )
)
