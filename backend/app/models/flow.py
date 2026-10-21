"""迎新流程模板、节点与依赖（轻量 DAG，不引入 BPMN 引擎）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDMixin

NODE_TYPES = ("form", "material", "verify", "payment", "offline", "notice")


class FlowTemplate(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "flow_templates"
    __table_args__ = (UniqueConstraint("campus_id", "code", "version", name="uq_flow_template_version"),)

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    campus_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("campuses.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    code: Mapped[str] = mapped_column(String(60), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)  # draft/published/archived
    description: Mapped[str] = mapped_column(Text, default="")
    audience: Mapped[str] = mapped_column(String(30), default="all")  # all/本科/专科/研究生
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)

    nodes: Mapped[list["FlowNode"]] = relationship(
        back_populates="template",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="FlowNode.order_no",
    )


class FlowNode(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "flow_nodes"
    __table_args__ = (UniqueConstraint("template_id", "code", name="uq_flow_node_code"),)

    template_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("flow_templates.id", ondelete="CASCADE"), index=True
    )
    code: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(120))
    order_no: Mapped[int] = mapped_column(Integer, default=0)
    node_type: Mapped[str] = mapped_column(String(20), default="form")
    description: Mapped[str] = mapped_column(Text, default="")
    icon: Mapped[str] = mapped_column(String(40), default="")
    is_required: Mapped[bool] = mapped_column(Boolean, default=True)

    # 学生办理时需要的表单字段：[{"key","label","type","required","options","placeholder"}]
    form_fields: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    # 所需材料：[{"key","label","accept","max_count","required"}]
    required_materials: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)

    need_verify: Mapped[bool] = mapped_column(Boolean, default=False)
    verifier_role: Mapped[str] = mapped_column(String(40), default="counselor")
    checkin_point_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("checkin_points.id", ondelete="SET NULL"), nullable=True
    )
    estimated_minutes: Mapped[int] = mapped_column(Integer, default=5)
    # 扩展配置：缴费金额、开放时间窗、跳转链接等
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    template: Mapped[FlowTemplate] = relationship(back_populates="nodes")

    dependencies: Mapped[list["FlowNodeDependency"]] = relationship(
        back_populates="node",
        cascade="all, delete-orphan",
        lazy="selectin",
        foreign_keys="FlowNodeDependency.node_id",
    )


class FlowNodeDependency(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "flow_node_deps"
    __table_args__ = (UniqueConstraint("node_id", "depends_on_node_id", name="uq_flow_node_dep"),)

    node_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("flow_nodes.id", ondelete="CASCADE"), index=True
    )
    depends_on_node_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("flow_nodes.id", ondelete="CASCADE"), index=True
    )

    node: Mapped[FlowNode] = relationship(back_populates="dependencies", foreign_keys=[node_id])
