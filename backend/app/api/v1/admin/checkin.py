"""管理端—现场扫码核销与实时大屏。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_perms
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import User
from app.services.audit import log_action
from app.services.checkin import (
    compute_metrics, material_pending_count, queue_snapshot, recent_scans, resolve_student,
    today_metrics,
)
from app.services.checkin import confirm_node as do_confirm

router = APIRouter(prefix="/checkin", tags=["管理端-现场核销"])


class ResolveRequest(BaseModel):
    token: str = ""
    student_no: str = ""


class ConfirmRequest(BaseModel):
    student_id: uuid.UUID
    node_id: uuid.UUID
    method: str = Field(default="code", pattern="^(qr|code)$")
    jti: str = ""


@router.post("/resolve", summary="扫码/输码换取学生与待核验环节")
async def resolve(
    payload: ResolveRequest,
    user: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict:
    data = await resolve_student(
        db, tenant.school_id, token=payload.token.strip(), student_no=payload.student_no.strip()
    )
    data["operator"] = user.name or user.username
    return data


@router.post("/confirm", summary="一键核验环节")
async def confirm(
    payload: ConfirmRequest,
    request: Request,
    user: User = Depends(require_perms("student:review")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict:
    tenant.ensure_writable()
    result = await do_confirm(
        db,
        school_id=tenant.school_id,
        operator=user,
        student_id=payload.student_id,
        node_id=payload.node_id,
        method=payload.method,
        jti=payload.jti,
    )
    await log_action(
        db, action="checkin_confirm", module="checkin", target=result["student_no"],
        detail={"node_id": str(payload.node_id), "method": payload.method},
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    await refresh_after_confirm(db, tenant.school_id)
    return result


async def refresh_after_confirm(db: AsyncSession, school_id: uuid.UUID) -> None:
    from app.services.checkin import refresh_metrics

    try:
        await refresh_metrics(db, school_id)
        await db.commit()
    except Exception as exc:  # 指标刷新失败不影响核销结果
        from app.core.logging import get_logger

        get_logger(__name__).warning("刷新指标失败: %s", exc)
        await db.rollback()


@router.get("/board", summary="现场大屏数据")
async def board(
    _: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict:
    metrics = await today_metrics(db, tenant.school_id)
    if not metrics.get("cached"):
        # 首屏兜底：顺手算一次并落库，避免大屏每次都实时扫表
        try:
            from app.services.checkin import refresh_metrics

            await refresh_metrics(db, tenant.school_id)
            await db.commit()
        except Exception:
            await db.rollback()
    return {
        "school_name": tenant.school.name if tenant.school else "",
        "metrics": metrics,
        "recent": await recent_scans(db, tenant.school_id, 10),
        "queue": await queue_snapshot(db, tenant.school_id),
        "pending_materials": await material_pending_count(db, tenant.school_id),
    }


@router.get("/metrics/live", summary="实时指标（不读缓存）")
async def metrics_live(
    _: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await compute_metrics(db, tenant.school_id)
