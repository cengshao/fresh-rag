"""校园地图点位与推荐路线。"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Boolean, Float, ForeignKey, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDMixin

POINT_CATEGORIES = (
    "gate", "checkin", "dorm", "teaching", "canteen", "library",
    "medical", "service", "parking", "sports", "other",
)


class MapPoint(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "map_points"

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    campus_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("campuses.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120), index=True)
    category: Mapped[str] = mapped_column(String(30), default="other", index=True)
    longitude: Mapped[float] = mapped_column(Float)
    latitude: Mapped[float] = mapped_column(Float)
    address: Mapped[str] = mapped_column(String(200), default="")
    icon: Mapped[str] = mapped_column(String(40), default="")
    color: Mapped[str] = mapped_column(String(20), default="#1E5EFF")
    description: Mapped[str] = mapped_column(Text, default="")
    open_time: Mapped[str] = mapped_column(String(80), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    images: Mapped[list[str]] = mapped_column(JSON, default=list)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    checkin_point_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("checkin_points.id", ondelete="SET NULL"), nullable=True
    )
    is_public: Mapped[bool] = mapped_column(Boolean, default=True)
    is_key_point: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class MapRoute(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "map_routes"

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    campus_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("campuses.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    route_type: Mapped[str] = mapped_column(String(20), default="walk")  # walk/shuttle/bus/drive
    from_point_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("map_points.id", ondelete="SET NULL"), nullable=True
    )
    to_point_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("map_points.id", ondelete="SET NULL"), nullable=True
    )
    # 途经点：[{"name":"","longitude":0,"latitude":0}]
    waypoints: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    # 高德返回的折线坐标串 "lng,lat;lng,lat"
    polyline: Mapped[str] = mapped_column(Text, default="")
    distance_m: Mapped[int] = mapped_column(Integer, default=0)
    duration_min: Mapped[int] = mapped_column(Integer, default=0)
    description: Mapped[str] = mapped_column(Text, default="")
    steps: Mapped[list[str]] = mapped_column(JSON, default=list)
    is_recommended: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    from_point: Mapped["MapPoint | None"] = relationship(
        lazy="selectin", foreign_keys=[from_point_id]
    )
    to_point: Mapped["MapPoint | None"] = relationship(
        lazy="selectin", foreign_keys=[to_point_id]
    )
