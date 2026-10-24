"""管理端—学校信息与组织架构配置（全部作用于「当前学校」）。"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.admin.crud import build_crud_router
from app.core.deps import require_perms
from app.core.exceptions import NotFoundError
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
        has_status=False,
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
