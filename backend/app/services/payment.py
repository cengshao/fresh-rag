"""缴费：下单、调起、回调入账、超时关单与主动查单。

设计要点（与第三方网关解耦）：
- 金额只在服务端配置里取（`flow_nodes.config.amount_fen`），不接受前端传值
- 回调是唯一可信的入账来源，业务接口只负责「查」和「发起」
- 回调幂等靠 `UPDATE ... WHERE status='pending'` 的影响行数，不靠先查后写
- 金额不一致直接拒绝：这是防篡改的最后一道
"""

from __future__ import annotations

import json
import random
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.models import (
    DormBed,
    DormRoom,
    FeeItem,
    FlowNode,
    PaymentOrder,
    Student,
    StudentFlowProgress,
    StudentRequest,
)
from app.services.flow_service import ensure_progress_rows, refresh_student_percent
from app.services.payment_gateway import NotifyResult, get_gateway

logger = get_logger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


def _new_trade_no() -> str:
    return f"PAY{_now().strftime('%Y%m%d%H%M%S')}{random.randint(0, 999999):06d}"


def node_amount_fen(node: FlowNode) -> int:
    """缴费金额（分）。只认节点配置，前端传什么都不能作数。

    管理端「缴费信息」里填的是 `config.amount`（单位：元），这里换算成分；
    也接受直接写 `amount_fen` 的配置。用 Decimal 换算，避免 0.1*100=10.000000000000002。
    """
    config = node.config or {}
    if config.get("amount_fen") is not None:
        try:
            return max(0, int(config["amount_fen"]))
        except (TypeError, ValueError):
            return 0
    raw = config.get("amount")
    if raw in (None, ""):
        return 0
    try:
        return max(0, int(Decimal(str(raw)) * 100))
    except (InvalidOperation, TypeError, ValueError):
        return 0


async def _student_room_type(db: AsyncSession, student: Student) -> str:
    """学生已选床位的房间类型；没选床返回空串（只匹配不限宿舍类型的规则）。"""
    value = (
        await db.execute(
            select(DormRoom.room_type)
            .join(DormBed, DormBed.room_id == DormRoom.id)
            .where(DormBed.student_id == student.id)
            .limit(1)
        )
    ).scalar_one_or_none()
    return value or ""


async def _is_aid_student(db: AsyncSession, student: Student) -> bool:
    """绿色通道申请已通过的学生可免缴标记了 exempt_for_aid 的收费项。"""
    row = (
        await db.execute(
            select(StudentRequest.id)
            .where(
                StudentRequest.student_id == student.id,
                StudentRequest.request_type == "green_channel",
                StudentRequest.status == "approved",
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    return row is not None


async def resolve_fees(
    db: AsyncSession, student: Student, node: FlowNode
) -> tuple[int, list[FeeItem]]:
    """按学生属性匹配收费项并求和。返回 (应缴总额分, 命中的收费项)。

    一条规则都没配时回退到节点上的 `config.amount`，兼容旧流程。
    """
    items = (
        await db.execute(
            select(FeeItem)
            .where(FeeItem.node_id == node.id, FeeItem.is_active.is_(True))
            .order_by(FeeItem.sort_order, FeeItem.created_at)
        )
    ).scalars().all()
    if not items:
        return node_amount_fen(node), []

    room_type = ""
    aid: bool | None = None
    matched: list[FeeItem] = []
    for item in items:
        if item.major_id is not None and item.major_id != student.major_id:
            continue
        if item.room_type:
            if not room_type:
                room_type = await _student_room_type(db, student)
            if item.room_type != room_type:
                continue
        matched.append(item)

    if not matched:
        return 0, []

    total = 0
    for item in matched:
        if item.exempt_for_aid:
            if aid is None:
                aid = await _is_aid_student(db, student)
            if aid:
                continue
        total += max(0, item.amount_fen)
    return total, matched


async def create_order(
    db: AsyncSession, student: Student, node_id: uuid.UUID
) -> tuple[PaymentOrder | None, bool]:
    """创建或复用待支付单。返回 (订单, 是否复用)。

    订单为 None 表示应缴金额为 0（全额减免），调用方应提示「无需支付」，
    节点已经在这里直接完成。
    """
    node = (
        await db.execute(
            select(FlowNode).where(
                FlowNode.id == node_id, FlowNode.node_type == "payment"
            )
        )
    ).scalar_one_or_none()
    if node is None:
        raise NotFoundError("缴费环节不存在")

    amount, fee_items = await resolve_fees(db, student, node)
    if amount <= 0:
        if fee_items:
            # 命中规则但被全额减免：直接把节点办完，不产生支付单
            await _complete_node(db, student.id, node_id)
            return None, False
        raise ValidationError("该缴费环节未配置金额，请按学校通知办理")

    existing = (
        await db.execute(
            select(PaymentOrder)
            .where(
                PaymentOrder.student_id == student.id,
                PaymentOrder.node_id == node_id,
                PaymentOrder.status == "pending",
            )
            .order_by(PaymentOrder.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing is not None and existing.amount_fen == amount:
        return existing, True

    subject = node.name
    detail = "、".join(i.name for i in fee_items if i.name)
    if detail:
        subject = f"{node.name}（{detail}）"
    order = PaymentOrder(
        school_id=student.school_id,
        student_id=student.id,
        node_id=node_id,
        out_trade_no=_new_trade_no(),
        amount_fen=amount,
        channel=settings.PAYMENT_PROVIDER,
        status="pending",
        subject=subject[:120],
    )
    db.add(order)
    await db.flush()
    return order, False


async def prepay(db: AsyncSession, order: PaymentOrder) -> dict[str, Any]:
    if order.status != "pending":
        raise ValidationError("该缴费单已支付或已关闭")
    return get_gateway().create_prepay(order.out_trade_no, order.amount_fen, order.subject)


async def get_order(
    db: AsyncSession, student: Student, out_trade_no: str
) -> PaymentOrder:
    order = (
        await db.execute(
            select(PaymentOrder).where(
                PaymentOrder.out_trade_no == out_trade_no,
                PaymentOrder.student_id == student.id,
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("缴费单不存在")
    return order


async def apply_paid(
    db: AsyncSession,
    order: PaymentOrder,
    *,
    transaction_id: str,
    amount_fen: int,
    raw: dict[str, Any] | None = None,
) -> bool:
    """把订单置为已支付并推进流程节点。返回是否首次入账。

    `closed` 状态也允许入账：超时关单之后钱仍然到账的情况是真实存在的
    （支付页没关、网关延迟），当成重复回调忽略等于钱收了系统不知道。
    """
    if amount_fen != order.amount_fen:
        logger.error(
            "支付金额不符 out_trade_no=%s 期望=%s 实际=%s",
            order.out_trade_no, order.amount_fen, amount_fen,
        )
        raise ValidationError("支付金额与订单不一致")

    if order.status == "paid":
        logger.info("支付回调重复 out_trade_no=%s", order.out_trade_no)
        return False
    if order.status == "refunded":
        # 已退款的单又收到支付成功：可能退错了，必须让人看见
        logger.error(
            "已退款订单收到支付回调，需人工核实 out_trade_no=%s txn=%s",
            order.out_trade_no, transaction_id,
        )
        return False

    late = order.status == "closed"
    result = await db.execute(
        update(PaymentOrder)
        .where(
            PaymentOrder.id == order.id,
            PaymentOrder.status.in_(("pending", "closed")),
        )
        .values(
            status="paid",
            transaction_id=transaction_id,
            paid_at=_now(),
            closed_at=None,
            raw_notify=raw or {},
            remark="超时关闭后到账，已自动认账" if late else order.remark,
        )
    )
    if result.rowcount == 0:
        logger.info("支付回调重复 out_trade_no=%s", order.out_trade_no)
        return False

    order.status = "paid"
    order.transaction_id = transaction_id
    if late:
        logger.warning(
            "超时关单后到账，已重新入账 out_trade_no=%s txn=%s",
            order.out_trade_no, transaction_id,
        )
    if order.node_id is not None:
        await _complete_node(db, order.student_id, order.node_id)
    return True


async def refund(
    db: AsyncSession, order: PaymentOrder, *, reason: str = ""
) -> None:
    """退款并把缴费节点退回未办理，避免「钱退了但流程还是已完成」。"""
    if order.status != "paid":
        raise ValidationError("只有已支付的缴费单可以退款")
    if not get_gateway().refund(order.out_trade_no, order.amount_fen, reason):
        raise ValidationError("退款失败，请稍后重试或联系支付渠道")

    order.status = "refunded"
    order.remark = (f"已退款：{reason}" if reason else "已退款")[:255]
    if order.node_id is not None:
        await _reopen_node(db, order.student_id, order.node_id)
    logger.info("退款完成 out_trade_no=%s", order.out_trade_no)


async def _complete_node(
    db: AsyncSession, student_id: uuid.UUID, node_id: uuid.UUID
) -> None:
    """缴费成功后把对应流程节点置为已完成。"""
    student = await db.get(Student, student_id)
    if student is None:
        return
    template = await ensure_progress_rows(db, student)
    if template is None:
        return
    progress = (
        await db.execute(
            select(StudentFlowProgress).where(
                StudentFlowProgress.student_id == student_id,
                StudentFlowProgress.node_id == node_id,
            )
        )
    ).scalar_one_or_none()
    if progress is None or progress.status in ("completed", "verified"):
        return
    progress.status = "completed"
    progress.submitted_at = progress.submitted_at or _now()
    await refresh_student_percent(db, student)


async def _reopen_node(
    db: AsyncSession, student_id: uuid.UUID, node_id: uuid.UUID
) -> None:
    """退款后把节点退回未办理，否则会出现「钱退了、进度还是已完成」。"""
    student = await db.get(Student, student_id)
    if student is None:
        return
    progress = (
        await db.execute(
            select(StudentFlowProgress).where(
                StudentFlowProgress.student_id == student_id,
                StudentFlowProgress.node_id == node_id,
            )
        )
    ).scalar_one_or_none()
    if progress is None or progress.status not in ("completed", "verified"):
        return
    progress.status = "pending"
    progress.submitted_at = None
    progress.verified_at = None
    await refresh_student_percent(db, student)


async def handle_notify(
    db: AsyncSession, channel: str, headers: dict[str, str], raw_body: bytes
) -> bool:
    """处理第三方回调。返回是否首次入账。"""
    gateway = get_gateway()
    if channel != gateway.name:
        raise ValidationError(f"未知的支付渠道 {channel}")

    parsed: NotifyResult | None = gateway.verify_notify(headers, raw_body)
    if parsed is None:
        # 验签失败不能抛 4xx 之外的语义：网关会重试，日志要留痕
        raise ValidationError("回调验签失败")
    if not parsed.success:
        logger.warning("支付回调标记失败 out_trade_no=%s", parsed.out_trade_no)
        return False

    order = (
        await db.execute(
            select(PaymentOrder).where(PaymentOrder.out_trade_no == parsed.out_trade_no)
        )
    ).scalar_one_or_none()
    if order is None:
        logger.warning("回调找不到订单 out_trade_no=%s", parsed.out_trade_no)
        raise NotFoundError("订单不存在")

    raw: dict[str, Any] = {}
    try:
        raw = json.loads(raw_body or b"{}")
    except ValueError:
        raw = {}
    return await apply_paid(
        db,
        order,
        transaction_id=parsed.transaction_id,
        amount_fen=parsed.amount_fen,
        raw=raw,
    )


async def close_expired(db: AsyncSession, *, limit: int = 200) -> int:
    """超时关单。返回关闭数量。"""
    cutoff = _now() - timedelta(minutes=settings.PAYMENT_TIMEOUT_MIN)
    ids = (
        await db.execute(
            select(PaymentOrder.id)
            .where(PaymentOrder.status == "pending", PaymentOrder.created_at < cutoff)
            .limit(limit)
        )
    ).scalars().all()
    if not ids:
        return 0
    result = await db.execute(
        update(PaymentOrder)
        .where(PaymentOrder.id.in_(ids), PaymentOrder.status == "pending")
        .values(status="closed", closed_at=_now())
    )
    if result.rowcount:
        logger.info("超时关单 closed=%s", result.rowcount)
    return int(result.rowcount or 0)


async def sync_pending(db: AsyncSession, *, limit: int = 50) -> int:
    """主动查单：回调丢失时兜底。

    真实网关这里应调用 `gateway.query()`；mock 网关不返回结果，等于只有超时关单生效。
    """
    gateway = get_gateway()
    cutoff = _now() - timedelta(minutes=max(1, settings.PAYMENT_TIMEOUT_MIN // 2))
    rows = (
        await db.execute(
            select(PaymentOrder)
            .where(PaymentOrder.status == "pending", PaymentOrder.created_at < cutoff)
            .order_by(PaymentOrder.created_at)
            .limit(limit)
        )
    ).scalars().all()

    paid = 0
    for order in rows:
        result = gateway.query(order.out_trade_no)
        if result is None or not result.success:
            continue
        if await apply_paid(
            db,
            order,
            transaction_id=result.transaction_id,
            amount_fen=result.amount_fen,
            raw={"source": "query"},
        ):
            paid += 1
    return paid
