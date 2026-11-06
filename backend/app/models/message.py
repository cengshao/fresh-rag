"""站内消息：一条消息 + 已读表，群发千人只落两条记录。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDMixin

CATEGORIES = ("notice", "todo", "approval", "system")


class Message(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "messages"
    # 列表与未读查询都是「本校 + 受众条件」再按 created_at 倒序，缺复合索引会走文件排序
    __table_args__ = (
        Index("ix_messages_school_created", "school_id", "created_at"),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    # all / dept / student
    audience: Mapped[str] = mapped_column(String(12), default="all", index=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("departments.id", ondelete="CASCADE"), nullable=True, index=True
    )
    student_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=True, index=True
    )
    category: Mapped[str] = mapped_column(String(20), default="notice", index=True)
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text, default="")
    link_type: Mapped[str] = mapped_column(String(20), default="")
    link_id: Mapped[str] = mapped_column(String(64), default="")
    is_auto: Mapped[bool] = mapped_column(Boolean, default=False)
    sender_name: Mapped[str] = mapped_column(String(64), default="学校")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MessageRead(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "message_reads"
    __table_args__ = (UniqueConstraint("message_id", "student_id", name="uq_message_read"),)

    message_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("messages.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
