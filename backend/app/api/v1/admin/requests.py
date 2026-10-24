"""管理端—申请审批、接站名单与物资统计。"""

from __future__ import annotations

import csv
import io
import uuid

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_perms, scoped_department_id
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import User
from app.services.audit import log_action
from app.services.request import (
    list_arrivals,
    list_requests,
    review_request,
    supply_stats,
)

router = APIRouter(prefix="/requests", tags=["管理端-申请"])


class ReviewIn(BaseModel):
    status: str
    comment: str = ""


@router.get("", summary="申请列表")
async def requests(
    status: str = Query(""),
    request_type: str = Query(""),
    department_id: uuid.UUID | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    user: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    # 院系角色强制本院系，忽略前端传入的他院系 id
    dept_scope = scoped_department_id(user)
    return await list_requests(
        db, tenant.school_id, status=status, request_type=request_type,
        department_id=dept_scope or department_id, page=page, size=size,
    )


@router.post("/{request_id}/review", summary="审批申请")
async def review(
    request_id: uuid.UUID,
    payload: ReviewIn,
    request: Request,
    user: User = Depends(require_perms("student:review")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    row = await review_request(
        db, tenant.school_id, request_id,
        status=payload.status, comment=payload.comment, reviewer=user,
    )
    await log_action(
        db, action=f"review_{row.request_type}", module="request", target=str(request_id),
        detail={"status": row.status}, user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    return {"id": str(row.id), "status": row.status}


@router.get("/arrivals", summary="接站名单")
async def arrivals(
    need_pickup: bool | None = Query(None),
    user: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    return await list_arrivals(
        db, tenant.school_id, need_pickup=need_pickup,
        department_id=scoped_department_id(user),
    )


@router.get("/arrivals/export", summary="导出接站名单 CSV")
async def export_arrivals(
    user: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    # 导出含手机号，必须与列表同一口径
    data = await list_arrivals(db, tenant.school_id, department_id=scoped_department_id(user))
    buf = io.StringIO()
    buf.write("\ufeff")  # Excel 识别 UTF-8
    writer = csv.writer(buf)
    writer.writerow(["姓名", "学号", "手机号", "到站时间", "交通方式", "车次/航班", "站点", "随行人数", "需要接站", "备注"])
    for item in data["items"]:
        writer.writerow([
            item["student_name"], item["student_no"], item["phone"], item["arrive_at"],
            item["transport_type"], item["transport_no"], item["station"],
            item["companions"], "是" if item["need_pickup"] else "否", item["note"],
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="arrivals.csv"'},
    )


@router.get("/supplies", summary="物资登记统计")
async def supplies(
    user: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    return await supply_stats(
        db, tenant.school_id, department_id=scoped_department_id(user)
    )
