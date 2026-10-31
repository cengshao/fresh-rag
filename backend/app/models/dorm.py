"""宿舍房间与床位（床位级分配与临时锁）。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDMixin

BED_STATUS = ("free", "locked", "occupied")


class DormRoom(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "dorm_rooms"
    __table_args__ = (UniqueConstraint("building_id", "room_no", name="uq_room_per_building"),)

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    campus_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("campuses.id", ondelete="CASCADE"), index=True
    )
    building_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dorm_buildings.id", ondelete="CASCADE"), index=True
    )
    floor: Mapped[int] = mapped_column(Integer, default=1)
    room_no: Mapped[str] = mapped_column(String(20))
    gender: Mapped[str] = mapped_column(String(10), default="不限")
    capacity: Mapped[int] = mapped_column(Integer, default=4)
    room_type: Mapped[str] = mapped_column(String(20), default="四人间")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    beds: Mapped[list[DormBed]] = relationship(
        back_populates="room", cascade="all, delete-orphan", lazy="selectin"
    )


class DormBed(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "dorm_beds"
    __table_args__ = (
        UniqueConstraint("room_id", "bed_no", name="uq_bed_per_room"),
        # 一名学生最多占用一张床；释放后 student_id 置空不受影响
        Index(
            "uq_dorm_bed_student",
            "student_id",
            unique=True,
            postgresql_where=text("student_id IS NOT NULL"),
            sqlite_where=text("student_id IS NOT NULL"),
        ),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    room_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dorm_rooms.id", ondelete="CASCADE"), index=True
    )
    bed_no: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(12), default="free", index=True)
    student_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("students.id", ondelete="SET NULL"), nullable=True, index=True
    )
    locked_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("students.id", ondelete="SET NULL"), nullable=True
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    room: Mapped[DormRoom] = relationship(back_populates="beds", lazy="selectin")
