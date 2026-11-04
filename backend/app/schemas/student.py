"""新生与报到进度 Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.validators import normalize_mobile_optional
from app.schemas.common import ORMModel, Timestamped


class StudentOut(Timestamped):
    campus_id: uuid.UUID
    student_no: str
    name: str
    gender: str = ""
    id_card_mask: str = ""
    phone: str = ""
    email: str = ""
    class_name: str = ""
    room_no: str = ""
    bed_no: str = ""
    hometown: str = ""
    arrival_method: str = ""
    arrival_time: str = ""
    checkin_status: str = "not_started"
    checkin_at: datetime | None = None
    progress_percent: int = 0
    is_active: bool = True
    # 为空表示还没走过「名单激活」，管理员据此决定是否显示「重置激活」
    activated_at: datetime | None = None
    department_id: uuid.UUID | None = None
    major_id: uuid.UUID | None = None
    dorm_building_id: uuid.UUID | None = None
    department_name: str = ""
    major_name: str = ""
    dorm_name: str = ""


class StudentCreate(BaseModel):
    campus_id: uuid.UUID
    student_no: str = Field(min_length=4, max_length=40)
    name: str = Field(min_length=1, max_length=60)
    gender: str = ""
    id_card: str = Field(default="", max_length=30)
    phone: str = ""
    email: str = ""
    department_id: uuid.UUID | None = None
    major_id: uuid.UUID | None = None
    dorm_building_id: uuid.UUID | None = None
    class_name: str = ""
    room_no: str = ""
    bed_no: str = ""
    hometown: str = ""
    remark: str = ""

    @field_validator("phone")
    @classmethod
    def _phone_format(cls, value: str) -> str:
        if value is None:
            return ""
        try:
            return normalize_mobile_optional(value)
        except ValueError as exc:
            raise ValueError("请填写 11 位手机号") from exc


class StudentUpdate(BaseModel):
    name: str | None = None
    gender: str | None = None
    phone: str | None = None
    email: str | None = None
    department_id: uuid.UUID | None = None
    major_id: uuid.UUID | None = None
    dorm_building_id: uuid.UUID | None = None
    class_name: str | None = None
    room_no: str | None = None
    bed_no: str | None = None
    hometown: str | None = None
    remark: str | None = None
    is_active: bool | None = None

    @field_validator("phone")
    @classmethod
    def _phone_format(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return normalize_mobile_optional(value)
        except ValueError as exc:
            raise ValueError("请填写 11 位手机号") from exc


class ImportError_(BaseModel):
    row: int
    student_no: str = ""
    message: str


class ImportResult(BaseModel):
    total: int = 0
    created: int = 0
    updated: int = 0
    failed: int = 0
    errors: list[ImportError_] = []
    batch_id: str = ""


class ProgressItem(BaseModel):
    node_id: uuid.UUID
    code: str
    name: str
    node_type: str
    description: str = ""
    icon: str = ""
    order_no: int = 0
    status: str = "pending"
    is_required: bool = True
    need_verify: bool = False
    verifier_role: str = ""
    checkin_point_id: uuid.UUID | None = None
    checkin_point_name: str = ""
    estimated_minutes: int = 5
    blocked_by: list[str] = []
    blocked_by_codes: list[str] = []
    can_submit: bool = False
    submitted_at: datetime | None = None
    verified_at: datetime | None = None
    reject_reason: str = ""
    form_data: dict = {}
    material_count: int = 0
    form_fields: list[dict] = []
    required_materials: list[dict] = []
    config: dict = {}


class ProgressOverview(BaseModel):
    template_id: uuid.UUID | None = None
    template_name: str = ""
    percent: int = 0
    completed: int = 0
    total: int = 0
    current_node_id: uuid.UUID | None = None
    items: list[ProgressItem] = []


class SubmitNodeRequest(BaseModel):
    form_data: dict = Field(default_factory=dict)
    remark: str = ""


class MaterialOut(Timestamped):
    student_id: uuid.UUID
    node_id: uuid.UUID | None = None
    material_key: str = ""
    label: str = ""
    file_name: str = ""
    file_size: int = 0
    mime: str = ""
    status: str = "pending"
    review_comment: str = ""
    url: str = ""

    @model_validator(mode="after")
    def _fill_url(self):
        """统一注入带签名的访问地址，前端不再拼接 /uploads 路径。"""
        if not self.url and self.id:
            from app.services.files import signed_url

            self.url = signed_url("material", str(self.id))
        return self


class ReviewRequest(BaseModel):
    status: str = Field(pattern="^(approved|rejected)$")
    comment: str = ""


class NodeReviewRequest(BaseModel):
    status: str = Field(pattern="^(verified|rejected)$")
    reason: str = ""


class StudentStats(BaseModel):
    total: int = 0
    checked_in: int = 0
    in_progress: int = 0
    not_started: int = 0
    pending_review: int = 0
    by_department: list[dict] = []
    by_dorm: list[dict] = []
    trend: list[dict] = []


class ProfileUpdate(BaseModel):
    phone: str | None = None
    email: str | None = None
    hometown: str | None = None
    emergency_contact: str | None = None
    emergency_phone: str | None = None
    arrival_method: str | None = None
    arrival_time: str | None = None

    @field_validator("phone", "emergency_phone")
    @classmethod
    def _phone_format(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return normalize_mobile_optional(value)
        except ValueError as exc:
            raise ValueError("请填写 11 位手机号") from exc


class HomeBadges(BaseModel):
    """首页角标：一次聚合，避免前端打 4 个接口造成首屏抖动。"""

    unread_messages: int = 0
    pending_materials: int = 0
    pending_requests: int = 0
    current_node_id: str | None = None
    current_node_name: str = ""
    must_do: list[str] = []  # 需要立即办理的入口 key


class HomeOverview(BaseModel):
    student: dict = {}
    school: dict = {}
    campus: dict = {}
    progress: ProgressOverview | None = None
    notices: list[dict] = []
    todo_count: int = 0
    hot_faqs: list[dict] = []
    countdown_days: int | None = None
    guide_text: str = ""
    badges: HomeBadges = HomeBadges()


class ChatPresetGroup(BaseModel):
    key: str
    label: str
    questions: list[str] = []


class StudentLoginInfo(ORMModel):
    id: uuid.UUID
    student_no: str
    name: str
