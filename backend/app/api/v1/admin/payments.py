"""管理端缴费：账单列表与退款。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_perms
from app.core.exceptions import NotFoundError
from app.core.pagination import Page, PageParams
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import FeeItem, FlowNode, PaymentOrder, Student, User
from app.schemas.common import Message
from app.schemas.payment import (
    FeeItemOut,
    FeeItemsIn,
    PaymentAdminOut,
    RefundIn,
)
from app.services.audit import log_action
from app.services.payment import refund

router = APIRouter(prefix="/payments", tags=["管理端-缴费"])


@router.get("", response_model=Page[PaymentAdminOut], summary="缴费单列表")
async def list_orders(
    status: str = Query("", description="pending / paid / closed / refunded"),
    q: str = Query("", description="单号或收费项目"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    _: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    conditions = [PaymentOrder.school_id == tenant.school_id]
    if status:
        conditions.append(PaymentOrder.status == status)
    if q:
        like = f"%{q.strip()}%"
        conditions.append(
            or_(PaymentOrder.out_trade_no.ilike(like), PaymentOrder.subject.ilike(like))
        )

    total = int(
        (await db.execute(select(func.count()).select_from(PaymentOrder).where(*conditions)))
        .scalar_one()
    )
    rows = (
        await db.execute(
            select(PaymentOrder, Student.student_no, Student.name)
            .join(Student, Student.id == PaymentOrder.student_id)
            .where(*conditions)
            .order_by(PaymentOrder.created_at.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
    ).all()

    items = [
        PaymentAdminOut(
            out_trade_no=order.out_trade_no,
            node_id=order.node_id,
            amount_fen=order.amount_fen,
            amount_yuan=f"{order.amount_fen / 100:.2f}",
            channel=order.channel,
            status=order.status,
            subject=order.subject,
            transaction_id=order.transaction_id or "",
            paid_at=order.paid_at,
            created_at=order.created_at,
            student_no=student_no,
            student_name=student_name,
        )
        for order, student_no, student_name in rows
    ]
    return Page.build(items, total, PageParams(page=page, size=size))


@router.post("/{out_trade_no}/refund", response_model=Message, summary="退款")
async def refund_order(
    out_trade_no: str,
    payload: RefundIn,
    request: Request,
    user: User = Depends(require_perms("student:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    order = (
        await db.execute(
            select(PaymentOrder).where(
                PaymentOrder.out_trade_no == out_trade_no,
                PaymentOrder.school_id == tenant.school_id,
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("缴费单不存在")

    await refund(db, order, reason=payload.reason)
    await log_action(
        db, action="refund", module="payment", target=out_trade_no,
        detail={"amount_fen": order.amount_fen, "reason": payload.reason},
        user=user, request=request,
    )
    await db.commit()
    return Message(message="退款成功，缴费环节已退回未办理")


@router.get("/{out_trade_no}", response_model=PaymentAdminOut, summary="缴费单详情")
async def order_detail(
    out_trade_no: str,
    _: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    row = (
        await db.execute(
            select(PaymentOrder, Student.student_no, Student.name)
            .join(Student, Student.id == PaymentOrder.student_id)
            .where(
                PaymentOrder.out_trade_no == out_trade_no,
                PaymentOrder.school_id == tenant.school_id,
            )
        )
    ).first()
    if row is None:
        raise NotFoundError("缴费单不存在")
    order, student_no, student_name = row
    return PaymentAdminOut(
        out_trade_no=order.out_trade_no,
        node_id=order.node_id,
        amount_fen=order.amount_fen,
        amount_yuan=f"{order.amount_fen / 100:.2f}",
        channel=order.channel,
        status=order.status,
        subject=order.subject,
        transaction_id=order.transaction_id or "",
        paid_at=order.paid_at,
        created_at=order.created_at,
        student_no=student_no,
        student_name=student_name,
    )


@router.get("/fees/{node_id}", response_model=list[FeeItemOut], summary="收费项目列表")
async def list_fees(
    node_id: uuid.UUID,
    _: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(FeeItem)
            .where(
                FeeItem.node_id == node_id,
                FeeItem.school_id == tenant.school_id,
            )
            .order_by(FeeItem.sort_order, FeeItem.created_at)
        )
    ).scalars().all()
    return [
        FeeItemOut(
            id=i.id,
            name=i.name,
            amount_fen=i.amount_fen,
            amount_yuan=f"{i.amount_fen / 100:.2f}",
            major_id=i.major_id,
            room_type=i.room_type,
            exempt_for_aid=i.exempt_for_aid,
        )
        for i in rows
    ]


@router.put("/fees/{node_id}", response_model=list[FeeItemOut], summary="全量替换收费项目")
async def replace_fees(
    node_id: uuid.UUID,
    payload: FeeItemsIn,
    request: Request,
    user: User = Depends(require_perms("student:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    node = (
        await db.execute(
            select(FlowNode).where(
                FlowNode.id == node_id, FlowNode.node_type == "payment"
            )
        )
    ).scalar_one_or_none()
    if node is None:
        raise NotFoundError("缴费环节不存在")

    await db.execute(
        delete(FeeItem).where(
            FeeItem.node_id == node_id, FeeItem.school_id == tenant.school_id
        )
    )
    for index, item in enumerate(payload.items):
        db.add(
            FeeItem(
                school_id=tenant.school_id,
                node_id=node_id,
                name=item.name[:80],
                amount_fen=item.amount_fen,
                major_id=item.major_id,
                room_type=item.room_type[:20],
                exempt_for_aid=item.exempt_for_aid,
                sort_order=item.sort_order or index,
            )
        )
    await log_action(
        db, action="update", module="payment", target=f"fees:{node.name}",
        detail={"count": len(payload.items)}, user=user, request=request,
    )
    await db.commit()

    rows = (
        await db.execute(
            select(FeeItem)
            .where(FeeItem.node_id == node_id, FeeItem.school_id == tenant.school_id)
            .order_by(FeeItem.sort_order, FeeItem.created_at)
        )
    ).scalars().all()
    return [
        FeeItemOut(
            id=i.id,
            name=i.name,
            amount_fen=i.amount_fen,
            amount_yuan=f"{i.amount_fen / 100:.2f}",
            major_id=i.major_id,
            room_type=i.room_type,
            exempt_for_aid=i.exempt_for_aid,
        )
        for i in rows
    ]


__all__ = ["router"]
