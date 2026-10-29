"""新生、报到进度与材料。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDMixin
from app.models.organization import Department, DormBuilding, Major

PROGRESS_STATUS = ("pending", "in_progress", "submitted", "verified", "rejected", "completed", "skipped")


class Student(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "students"
    # 学号只在同一学校内唯一：不同学校可以有相同学号
    __table_args__ = (
        UniqueConstraint("school_id", "student_no", name="uq_student_no_per_school"),
        Index("ix_students_school_campus_status", "school_id", "campus_id", "checkin_status"),
        Index("ix_students_school_checkin_at", "school_id", "checkin_at"),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    campus_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("campuses.id", ondelete="CASCADE"), index=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    major_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("majors.id", ondelete="SET NULL"), nullable=True, index=True
    )
    dorm_building_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dorm_buildings.id", ondelete="SET NULL"), nullable=True
    )

    student_no: Mapped[str] = mapped_column(String(40), index=True)
    name: Mapped[str] = mapped_column(String(60), index=True)
    gender: Mapped[str] = mapped_column(String(10), default="")
    id_card_encrypted: Mapped[str] = mapped_column(Text, default="")
    id_card_mask: Mapped[str] = mapped_column(String(40), default="")
    phone: Mapped[str] = mapped_column(String(20), default="", index=True)
    email: Mapped[str] = mapped_column(String(120), default="")
    class_name: Mapped[str] = mapped_column(String(60), default="")
    room_no: Mapped[str] = mapped_column(String(30), default="")
    bed_no: Mapped[str] = mapped_column(String(20), default="")
    hometown: Mapped[str] = mapped_column(String(120), default="")
    emergency_contact: Mapped[str] = mapped_column(String(60), default="")
    emergency_phone: Mapped[str] = mapped_column(String(20), default="")
    arrival_method: Mapped[str] = mapped_column(String(40), default="")
    arrival_time: Mapped[str] = mapped_column(String(60), default="")
    remark: Mapped[str] = mapped_column(Text, default="")

    password_hash: Mapped[str] = mapped_column(String(255), default="")
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # 学生自助激活（认领名单账号）的时间；为空表示仍是名单里的初始密码状态
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)

    template_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("flow_templates.id", ondelete="SET NULL"), nullable=True
    )
    checkin_status: Mapped[str] = mapped_column(String(20), default="not_started", index=True)
    checkin_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    progress_percent: Mapped[int] = mapped_column(Integer, default=0)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consent_version: Mapped[str] = mapped_column(String(20), default="")
    # 批量导入批次：只记录“本批次新建”的新生，用于撤销导入
    import_batch_id: Mapped[str] = mapped_column(String(40), default="", index=True)

    progresses: Mapped[list[StudentFlowProgress]] = relationship(
        back_populates="student", cascade="all, delete-orphan", lazy="select"
    )
    department: Mapped[Department | None] = relationship(
        lazy="selectin", foreign_keys=[department_id]
    )
    major: Mapped[Major | None] = relationship(lazy="selectin", foreign_keys=[major_id])
    dorm: Mapped[DormBuilding | None] = relationship(
        lazy="selectin", foreign_keys=[dorm_building_id]
    )


class StudentFlowProgress(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "student_flow_progress"
    __table_args__ = (UniqueConstraint("student_id", "node_id", name="uq_student_node_progress"),)

    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    template_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), index=True)
    node_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("flow_nodes.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    form_data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verifier_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    verifier_name: Mapped[str] = mapped_column(String(60), default="")
    reject_reason: Mapped[str] = mapped_column(Text, default="")
    remark: Mapped[str] = mapped_column(Text, default="")

    student: Mapped[Student] = relationship(back_populates="progresses")


class Material(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "materials"

    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    node_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("flow_nodes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    material_key: Mapped[str] = mapped_column(String(60), default="")
    label: Mapped[str] = mapped_column(String(120), default="")
    file_name: Mapped[str] = mapped_column(String(255), default="")
    file_path: Mapped[str] = mapped_column(String(500), default="")
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    mime: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending/approved/rejected
    review_comment: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
