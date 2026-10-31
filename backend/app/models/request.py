"""通用申请单、接站登记与物资登记。

绿色通道、缓交住宿费、补办校园卡等都属于「学生提交 → 学校审批」，
统一用 `StudentRequest`（request_type + form_data）承载，避免每类业务建一张表。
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
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDMixin

REQUEST_TYPES = {
    "green_channel": "绿色通道",
    "fee_deferral": "缓交费用",
    "dorm_change": "调宿申请",
    "card_replace": "补办校园卡",
}

REQUEST_STATUS = ("pending", "approved", "rejected", "cancelled")


class StudentRequest(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "student_requests"
    __table_args__ = (
        # 同一学生同一类型只允许一张在途申请；rejected 后可重新提交
        Index(
            "uq_student_request_pending",
            "student_id",
            "request_type",
            unique=True,
            postgresql_where=text("status IN ('pending', 'approved')"),
            sqlite_where=text("status IN ('pending', 'approved')"),
        ),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    request_type: Mapped[str] = mapped_column(String(30), default="green_channel", index=True)
    form_data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    attachments: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewer_name: Mapped[str] = mapped_column(String(64), default="")
    review_comment: Mapped[str] = mapped_column(Text, default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ArrivalPlan(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "arrival_plans"

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), unique=True, index=True
    )
    arrive_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    transport_type: Mapped[str] = mapped_column(String(20), default="train")
    transport_no: Mapped[str] = mapped_column(String(40), default="")
    station: Mapped[str] = mapped_column(String(60), default="")
    companions: Mapped[int] = mapped_column(Integer, default=0)
    need_pickup: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str] = mapped_column(String(200), default="")


class SupplyOrder(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "supply_orders"
    __table_args__ = (
        # 同一学生同一物资只保留一条登记，并发 upsert 由数据库兜底
        Index("uq_supply_order_type", "student_id", "item_type", unique=True),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    item_type: Mapped[str] = mapped_column(String(30), default="uniform", index=True)
    size: Mapped[str] = mapped_column(String(10), default="")
    qty: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    picked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
