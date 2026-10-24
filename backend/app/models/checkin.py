"""现场报到：核销记录、环节预约、每日指标。"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDMixin


class CheckinScan(UUIDMixin, TimestampMixin, Base):
    """扫码/输码核销留痕。token_jti 唯一，天然防重放。"""

    __tablename__ = "checkin_scans"
    __table_args__ = (UniqueConstraint("token_jti", name="uq_checkin_scan_jti"),)

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    node_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("flow_nodes.id", ondelete="SET NULL"), nullable=True
    )
    operator_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    operator_name: Mapped[str] = mapped_column(String(64), default="")
    method: Mapped[str] = mapped_column(String(20), default="qr")
    token_jti: Mapped[str] = mapped_column(String(64), default="")


class Appointment(UUIDMixin, TimestampMixin, Base):
    """环节预约/叫号。现场按 slot 排队，queue_no 为当日序号。"""

    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint("student_id", "node_id", "slot_start", name="uq_appointment_slot"),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    node_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("flow_nodes.id", ondelete="CASCADE"), index=True
    )
    slot_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    queue_no: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="booked", index=True)
    called_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MetricsDaily(UUIDMixin, TimestampMixin, Base):
    """按校按天的预聚合指标，供现场大屏与报表读取，避免高峰期扫全表。"""

    __tablename__ = "metrics_daily"
    __table_args__ = (UniqueConstraint("school_id", "stat_date", name="uq_metrics_per_day"),)

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    stat_date: Mapped[date] = mapped_column(Date, index=True)
    students_total: Mapped[int] = mapped_column(Integer, default=0)
    checked_in: Mapped[int] = mapped_column(Integer, default=0)
    submitted: Mapped[int] = mapped_column(Integer, default=0)
    avg_duration_sec: Mapped[int] = mapped_column(Integer, default=0)
    by_dept: Mapped[list] = mapped_column(JSON, default=list)
    node_backlog: Mapped[list] = mapped_column(JSON, default=list)
