"""缴费单：与流程节点解耦，一个节点可产生多张单（重试、退款后重付）。

关键约束：
- `(school_id, out_trade_no)` 唯一：第三方回调只认业务单号，重放不会重复入账
- 金额一律用「分」存整数，不碰浮点
- 状态只有四态，不套外卖那套多段订单状态
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDMixin

PAYMENT_STATUS = ("pending", "paid", "closed", "refunded")
PAYMENT_CHANNELS = ("mock", "wechat", "alipay", "offline")


class PaymentOrder(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "payment_orders"
    __table_args__ = (
        UniqueConstraint("school_id", "out_trade_no", name="uq_payment_out_trade_no"),
        Index("ix_payment_orders_student_status", "student_id", "status"),
        Index("ix_payment_orders_school_status", "school_id", "status", "created_at"),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    # 节点被删后支付记录仍要保留（对账需要），所以是 SET NULL
    node_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("flow_nodes.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    out_trade_no: Mapped[str] = mapped_column(String(40))
    # 第三方流水号：线下登记时为空
    transaction_id: Mapped[str] = mapped_column(String(64), default="")
    amount_fen: Mapped[int] = mapped_column(Integer, default=0)
    channel: Mapped[str] = mapped_column(String(16), default="mock")
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    subject: Mapped[str] = mapped_column(String(120), default="")
    remark: Mapped[str] = mapped_column(String(255), default="")

    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # 回调原文留档：对账与纠纷排查时唯一可信来源
    raw_notify: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
