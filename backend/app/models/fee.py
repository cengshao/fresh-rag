"""收费项目：同一缴费节点下按专业、宿舍类型差异化定价。

一个节点可以配多条规则，下单时按学生属性匹配后求和。
一条规则都没配时回退到 `flow_nodes.config.amount`，兼容旧数据。
"""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDMixin


class FeeItem(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "fee_items"
    __table_args__ = (
        Index("ix_fee_items_node_active", "node_id", "is_active"),
        Index("ix_fee_items_school_major", "school_id", "major_id"),
    )

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    # 为空表示全校通用
    campus_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("campuses.id", ondelete="CASCADE"),
        nullable=True, index=True,
    )
    node_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("flow_nodes.id", ondelete="CASCADE"), index=True
    )

    name: Mapped[str] = mapped_column(String(80), default="")
    amount_fen: Mapped[int] = mapped_column(Integer, default=0)

    # 匹配条件：为空表示不限
    major_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("majors.id", ondelete="CASCADE"),
        nullable=True, index=True,
    )
    room_type: Mapped[str] = mapped_column(String(20), default="")
    # 绿色通道 / 助学贷款学生可免缴这一项
    exempt_for_aid: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
