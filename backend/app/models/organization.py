"""学校、校区、院系、专业、宿舍楼、报到点。"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import Boolean, Date, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDMixin


class School(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "schools"

    name: Mapped[str] = mapped_column(String(120))
    short_name: Mapped[str] = mapped_column(String(40), default="")
    code: Mapped[str] = mapped_column(String(40), default="")
    logo_url: Mapped[str] = mapped_column(String(255), default="")
    cover_url: Mapped[str] = mapped_column(String(255), default="")
    intro: Mapped[str] = mapped_column(Text, default="")
    address: Mapped[str] = mapped_column(String(255), default="")
    website: Mapped[str] = mapped_column(String(255), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    email: Mapped[str] = mapped_column(String(120), default="")
    report_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    report_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    theme_color: Mapped[str] = mapped_column(String(20), default="#1E5EFF")
    welcome_text: Mapped[str] = mapped_column(Text, default="")
    service_hours: Mapped[str] = mapped_column(String(120), default="8:00-22:00")
    hotline: Mapped[str] = mapped_column(String(40), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    campuses: Mapped[list["Campus"]] = relationship(
        back_populates="school", cascade="all, delete-orphan", lazy="selectin"
    )


class Campus(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "campuses"

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    code: Mapped[str] = mapped_column(String(40), default="")
    address: Mapped[str] = mapped_column(String(255), default="")
    longitude: Mapped[float] = mapped_column(Float, default=116.397428)
    latitude: Mapped[float] = mapped_column(Float, default=39.90923)
    zoom: Mapped[int] = mapped_column(Integer, default=16)
    map_provider: Mapped[str] = mapped_column(String(20), default="amap")
    map_key: Mapped[str] = mapped_column(String(120), default="")
    base_map_image: Mapped[str] = mapped_column(String(255), default="")
    guide_text: Mapped[str] = mapped_column(Text, default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_main: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    school: Mapped[School] = relationship(back_populates="campuses", lazy="selectin")


class Department(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "departments"

    campus_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("campuses.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    code: Mapped[str] = mapped_column(String(40), default="")
    contact: Mapped[str] = mapped_column(String(80), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    location: Mapped[str] = mapped_column(String(160), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    majors: Mapped[list["Major"]] = relationship(
        back_populates="department", cascade="all, delete-orphan", lazy="selectin"
    )


class Major(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "majors"

    department_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("departments.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    code: Mapped[str] = mapped_column(String(40), default="")
    level: Mapped[str] = mapped_column(String(20), default="本科")
    duration: Mapped[int] = mapped_column(Integer, default=4)
    tuition: Mapped[str] = mapped_column(String(40), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    department: Mapped[Department] = relationship(back_populates="majors", lazy="selectin")


class DormBuilding(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "dorm_buildings"

    campus_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("campuses.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    code: Mapped[str] = mapped_column(String(40), default="")
    gender: Mapped[str] = mapped_column(String(10), default="不限")
    floors: Mapped[int] = mapped_column(Integer, default=6)
    rooms: Mapped[int] = mapped_column(Integer, default=0)
    capacity: Mapped[int] = mapped_column(Integer, default=0)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    checkin_point_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("checkin_points.id", ondelete="SET NULL"), nullable=True
    )
    description: Mapped[str] = mapped_column(Text, default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    checkin_point: Mapped["CheckinPoint | None"] = relationship(lazy="selectin")


class CheckinPoint(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "checkin_points"

    campus_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("campuses.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    code: Mapped[str] = mapped_column(String(40), default="")
    point_type: Mapped[str] = mapped_column(String(30), default="general")
    address: Mapped[str] = mapped_column(String(200), default="")
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    open_time: Mapped[str] = mapped_column(String(60), default="")
    contact: Mapped[str] = mapped_column(String(80), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
