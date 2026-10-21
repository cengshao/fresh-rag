"""管理端—报表、预警与导出。"""

from __future__ import annotations

import csv
import io
import uuid

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_perms
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import User
from app.services.report import at_risk, export_rows, overview

router = APIRouter(prefix="/reports", tags=["管理端-报表"])


@router.get("/overview", summary="报到总览与环节漏斗")
async def overview_api(
    campus_id: uuid.UUID | None = Query(None),
    _: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    campus_id = tenant.require_campus(campus_id)
    return await overview(db, tenant.school_id, campus_id=campus_id)


@router.get("/at-risk", summary="未报到预警名单")
async def at_risk_api(
    _: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    return await at_risk(db, tenant.school_id)


@router.get("/export", summary="导出报表 CSV")
async def export_api(
    _: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    rows = await export_rows(db, tenant.school_id)
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    for row in rows:
        writer.writerow(row)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="report.csv"'},
    )
