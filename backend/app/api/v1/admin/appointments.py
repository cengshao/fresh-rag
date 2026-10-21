"""管理端—预约队列与叫号。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_perms
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import User
from app.services.appointment import call_next, finish, list_today
from app.services.checkin import queue_snapshot

router = APIRouter(prefix="/appointments", tags=["管理端-预约叫号"])


@router.get("", summary="今日预约队列")
async def today(
    _: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    return {
        "items": await list_today(db, tenant.school_id),
        "snapshot": await queue_snapshot(db, tenant.school_id),
    }


@router.post("/{appointment_id}/call", summary="叫号")
async def call(
    appointment_id: uuid.UUID,
    _: User = Depends(require_perms("student:review")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    result = await call_next(db, tenant.school_id, appointment_id)
    await db.commit()
    return result


@router.post("/{appointment_id}/finish", summary="完成办理")
async def done(
    appointment_id: uuid.UUID,
    _: User = Depends(require_perms("student:review")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    result = await finish(db, tenant.school_id, appointment_id)
    await db.commit()
    return result
