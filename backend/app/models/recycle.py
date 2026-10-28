"""回收站：删除前保存一份可恢复的快照。"""

from __future__ import annotations

import uuid

from sqlalchemy import JSON, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDMixin


class RecycleBinEntry(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "recycle_bin_entries"

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    campus_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("campuses.id", ondelete="SET NULL"), nullable=True
    )
    # 表名，如 map_points；恢复时据此找到模型
    entity: Mapped[str] = mapped_column(String(40), index=True)
    label: Mapped[str] = mapped_column(String(80), default="")
    item_id: Mapped[str] = mapped_column(String(36), index=True)
    name: Mapped[str] = mapped_column(String(160), default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    deleted_by: Mapped[str] = mapped_column(String(80), default="")
