"""系统配置与审计日志。"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDMixin


class SystemConfig(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "system_configs"
    __table_args__ = (UniqueConstraint("school_id", "config_key", name="uq_system_config_key"),)

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    campus_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("campuses.id", ondelete="CASCADE"), nullable=True, index=True
    )
    config_key: Mapped[str] = mapped_column(String(80), index=True)
    config_value: Mapped[str] = mapped_column(Text, default="")
    group_name: Mapped[str] = mapped_column(String(40), default="general")
    description: Mapped[str] = mapped_column(String(255), default="")
    is_secret: Mapped[bool] = mapped_column(default=False)


class AuditLog(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_school_created", "school_id", "created_at"),
    )

    school_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    school_name: Mapped[str] = mapped_column(String(120), default="")
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    username: Mapped[str] = mapped_column(String(64), default="", index=True)
    actor_type: Mapped[str] = mapped_column(String(20), default="admin")  # admin/student/system
    action: Mapped[str] = mapped_column(String(40), default="", index=True)
    module: Mapped[str] = mapped_column(String(40), default="", index=True)
    target: Mapped[str] = mapped_column(String(200), default="")
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(300), default="")
    success: Mapped[bool] = mapped_column(default=True)
