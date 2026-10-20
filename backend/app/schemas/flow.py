"""迎新流程 Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel, Timestamped

NodeType = Literal["form", "material", "verify", "payment", "offline", "notice"]


class FlowNodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=60, pattern=r"^[a-z][a-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=120)
    order_no: int = Field(default=0, ge=0, le=999)
    node_type: NodeType = "form"
    description: str = ""
    icon: str = ""
    is_required: bool = True
    form_fields: list[dict[str, Any]] = Field(default_factory=list)
    required_materials: list[dict[str, Any]] = Field(default_factory=list)
    need_verify: bool = False
    verifier_role: str = "counselor"
    checkin_point_id: uuid.UUID | None = None
    estimated_minutes: int = Field(default=5, ge=0, le=600)
    config: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list, description="依赖节点的 code 列表")


class FlowNodeOut(ORMModel):
    id: uuid.UUID
    code: str
    name: str
    order_no: int
    node_type: str
    description: str = ""
    icon: str = ""
    is_required: bool = True
    form_fields: list[dict[str, Any]] = []
    required_materials: list[dict[str, Any]] = []
    need_verify: bool = False
    verifier_role: str = "counselor"
    checkin_point_id: uuid.UUID | None = None
    estimated_minutes: int = 5
    config: dict[str, Any] = {}
    depends_on: list[str] = []


class FlowTemplateCreate(BaseModel):
    campus_id: uuid.UUID
    name: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=1, max_length=60, pattern=r"^[a-z][a-z0-9_-]*$")
    description: str = ""
    audience: str = "all"
    nodes: list[FlowNodeIn] = Field(default_factory=list)


class FlowTemplateUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    description: str | None = None
    audience: str | None = None
    status: Literal["draft", "published", "archived"] | None = None
    is_active: bool | None = None
    nodes: list[FlowNodeIn] | None = None


class FlowTemplateOut(Timestamped):
    campus_id: uuid.UUID
    name: str
    code: str
    version: int
    status: str
    description: str = ""
    audience: str = "all"
    is_active: bool = False
    published_at: datetime | None = None
    node_count: int = 0
    student_count: int = 0


class FlowTemplateDetail(FlowTemplateOut):
    nodes: list[FlowNodeOut] = []


class FlowValidationError(BaseModel):
    node_code: str = ""
    message: str


class FlowValidationResult(BaseModel):
    valid: bool
    errors: list[FlowValidationError] = []
    order: list[str] = []


class FlowNodeReorder(BaseModel):
    node_ids: list[uuid.UUID]
