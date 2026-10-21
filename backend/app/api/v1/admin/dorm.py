"""管理端—宿舍床位总览与分配。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_perms
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import User
from app.services.dorm import admin_overview, assign, release, seed_rooms

router = APIRouter(prefix="/dorm", tags=["管理端-宿舍"])


class AssignRequest(BaseModel):
    student_id: uuid.UUID
    bed_id: uuid.UUID


@router.get("/overview", summary="床位总览")
async def overview(
    _: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    return await admin_overview(db, tenant.school_id)


@router.post("/assign", summary="分配床位")
async def assign_bed(
    payload: AssignRequest,
    _: User = Depends(require_perms("student:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    return await assign(db, tenant.school_id, payload.student_id, payload.bed_id)


@router.post("/beds/{bed_id}/release", summary="释放床位")
async def release_bed(
    bed_id: uuid.UUID,
    _: User = Depends(require_perms("student:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    return await release(db, tenant.school_id, bed_id)


@router.post("/seed", summary="按宿舍楼生成房间与床位（初始化用）")
async def seed(
    _: User = Depends(require_perms("student:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    campus_id = tenant.main_campus_id
    if campus_id is None:
        return {"created": 0}
    return {"created": await seed_rooms(db, tenant.school_id, campus_id)}
