"""学生端缴费：创建/复用支付单、取调起参数、查询、模拟支付。"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import get_current_student
from app.core.exceptions import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.db.session import get_db
from app.models import FlowNode, PaymentOrder, Student
from app.schemas.payment import (
    CreateOrderIn,
    FeeItemOut,
    FeeQuoteOut,
    PaymentOrderOut,
    PrepayOut,
)
from app.services.payment import (
    create_order,
    get_order,
    handle_notify,
    prepay,
    resolve_fees,
)
from app.services.payment_gateway import get_gateway

router = APIRouter(prefix="/payment", tags=["学生端-缴费"])
logger = get_logger(__name__)


def _to_out(order: PaymentOrder) -> PaymentOrderOut:
    return PaymentOrderOut(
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
    )


@router.get("/quote", response_model=FeeQuoteOut, summary="查询应缴明细")
async def quote(
    node_id: uuid.UUID = Query(...),
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    """按学生专业/宿舍类型与减免资格算出应缴金额，不产生支付单。"""
    node = await db.get(FlowNode, node_id)
    if node is None or node.node_type != "payment":
        raise NotFoundError("缴费环节不存在")
    amount, items = await resolve_fees(db, student, node)
    return FeeQuoteOut(
        node_id=node_id,
        amount_fen=amount,
        amount_yuan=f"{amount / 100:.2f}",
        exempted=amount == 0 and bool(items),
        items=[
            FeeItemOut(
                id=i.id,
                name=i.name,
                amount_fen=i.amount_fen,
                amount_yuan=f"{i.amount_fen / 100:.2f}",
                major_id=i.major_id,
                room_type=i.room_type,
                exempt_for_aid=i.exempt_for_aid,
            )
            for i in items
        ],
    )


@router.post("/orders", response_model=PaymentOrderOut, summary="创建或复用缴费单")
async def create(
    payload: CreateOrderIn,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    order, reused = await create_order(db, student, payload.node_id)
    await db.commit()
    if order is None:
        # 全额减免：节点已在服务层直接完成，不产生支付单
        return PaymentOrderOut(
            node_id=payload.node_id,
            amount_fen=0,
            amount_yuan="0.00",
            channel="",
            status="exempted",
            subject="已按减免政策免缴",
            created_at=datetime.now(UTC),
            exempted=True,
        )
    if reused:
        logger.info("复用待支付单 out_trade_no=%s", order.out_trade_no)
    return _to_out(order)


@router.get("/orders/{out_trade_no}", response_model=PaymentOrderOut, summary="查询缴费单")
async def detail(
    out_trade_no: str,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    return _to_out(await get_order(db, student, out_trade_no))


@router.post("/orders/{out_trade_no}/prepay", response_model=PrepayOut, summary="获取调起支付参数")
async def prepay_order(
    out_trade_no: str,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    order = await get_order(db, student, out_trade_no)
    params = await prepay(db, order)
    return PrepayOut(out_trade_no=order.out_trade_no, amount_fen=order.amount_fen, prepay=params)


@router.post("/orders/{out_trade_no}/mock-pay", response_model=PaymentOrderOut, summary="模拟支付成功")
async def mock_pay(
    out_trade_no: str,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    """仅 mock 网关可用。

    刻意不直接改订单状态，而是构造一条签名正确的回调走 `handle_notify`——
    这样演示路径与生产回调路径是同一段代码，不会出现「演示能过、线上不行」。
    """
    gateway = get_gateway()
    if gateway.name != "mock":
        raise ValidationError("当前支付渠道不支持模拟支付")
    if settings.ENV == "prod":
        raise ValidationError("生产环境不开放模拟支付")

    order = await get_order(db, student, out_trade_no)
    if order.status != "pending":
        raise ValidationError("该缴费单已支付或已关闭")

    transaction_id = f"MOCK{uuid.uuid4().hex[:16].upper()}"
    body = json.dumps(
        {
            "out_trade_no": order.out_trade_no,
            "amount_fen": order.amount_fen,
            "transaction_id": transaction_id,
            "success": True,
        }
    ).encode()
    signature = gateway.sign(order.out_trade_no, order.amount_fen, transaction_id)

    await handle_notify(db, gateway.name, {"x-pay-signature": signature}, body)
    await db.commit()
    await db.refresh(order)
    return _to_out(order)
