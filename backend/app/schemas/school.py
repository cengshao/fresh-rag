"""学校、校区、院系、专业、宿舍、报到点 Schema。"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import Timestamped


# ---------------- 学校 ----------------
class SchoolUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    short_name: str | None = Field(default=None, max_length=40)
    code: str | None = Field(default=None, max_length=40)
    logo_url: str | None = None
    cover_url: str | None = None
    intro: str | None = None
    address: str | None = None
    website: str | None = None
    phone: str | None = None
    email: str | None = None
    report_start: date | None = None
    report_end: date | None = None
    theme_color: str | None = None
    welcome_text: str | None = None
    service_hours: str | None = None
    hotline: str | None = None
    status: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None

    @model_validator(mode="after")
    def _check_period(self):
        if self.report_start and self.report_end and self.report_end < self.report_start:
            raise ValueError("报到结束日期不能早于开始日期")
        return self


class SchoolOut(Timestamped):
    name: str
    short_name: str = ""
    code: str = ""
    logo_url: str = ""
    cover_url: str = ""
    intro: str = ""
    address: str = ""
    website: str = ""
    phone: str = ""
    email: str = ""
    report_start: date | None = None
    report_end: date | None = None
    theme_color: str = "#1E5EFF"
    welcome_text: str = ""
    service_hours: str = ""
    hotline: str = ""
    status: str = "active"
    contact_name: str = ""
    contact_phone: str = ""
    quota_students: int = 0
    expire_at: date | None = None
    initialized_at: date | None = None


# ---------------- 校区 ----------------
class CampusBase(BaseModel):
    name: str = Field(max_length=80)
    code: str = Field(default="", max_length=40)
    address: str = ""
    longitude: float = Field(default=116.397428, ge=-180, le=180)
    latitude: float = Field(default=39.90923, ge=-90, le=90)
    zoom: int = Field(default=16, ge=3, le=20)
    map_provider: str = "amap"
    map_key: str = ""
    base_map_image: str = ""
    map_min_lng: float | None = Field(default=None, ge=-180, le=180)
    map_min_lat: float | None = Field(default=None, ge=-90, le=90)
    map_max_lng: float | None = Field(default=None, ge=-180, le=180)
    map_max_lat: float | None = Field(default=None, ge=-90, le=90)
    guide_text: str = ""
    sort_order: int = 0
    is_main: bool = False
    is_active: bool = True


class CampusCreate(CampusBase):
    pass


class CampusUpdate(BaseModel):
    name: str | None = None
    code: str | None = None
    address: str | None = None
    longitude: float | None = Field(default=None, ge=-180, le=180)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    zoom: int | None = Field(default=None, ge=3, le=20)
    map_provider: str | None = None
    map_key: str | None = None
    base_map_image: str | None = None
    map_min_lng: float | None = Field(default=None, ge=-180, le=180)
    map_min_lat: float | None = Field(default=None, ge=-90, le=90)
    map_max_lng: float | None = Field(default=None, ge=-180, le=180)
    map_max_lat: float | None = Field(default=None, ge=-90, le=90)
    guide_text: str | None = None
    sort_order: int | None = None
    is_main: bool | None = None
    is_active: bool | None = None


class CampusOut(Timestamped, CampusBase):
    school_id: uuid.UUID
    department_count: int = 0
    student_count: int = 0
    # 只读：这批边界属于哪张底图；与 base_map_image 不一致表示换图后待校准
    map_calibrated_image: str = ""
    # 只读：上一次校准快照 {"image": ..., "min_lng": ..., ...}
    map_prev_bounds: dict[str, Any] | None = None


class CampusMapBoundsIn(BaseModel):
    """底图校准提交的经纬度范围（图片西南角 / 东北角）。"""

    min_lng: float = Field(ge=-180, le=180)
    min_lat: float = Field(ge=-90, le=90)
    max_lng: float = Field(ge=-180, le=180)
    max_lat: float = Field(ge=-90, le=90)


# ---------------- 院系 ----------------
class DepartmentBase(BaseModel):
    name: str = Field(max_length=120)
    code: str = Field(default="", max_length=40)
    contact: str = ""
    phone: str = ""
    location: str = ""
    description: str = ""
    sort_order: int = 0
    is_active: bool = True


class DepartmentCreate(DepartmentBase):
    campus_id: uuid.UUID


class DepartmentUpdate(BaseModel):
    name: str | None = None
    code: str | None = None
    contact: str | None = None
    phone: str | None = None
    location: str | None = None
    description: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None


class DepartmentOut(Timestamped, DepartmentBase):
    campus_id: uuid.UUID
    major_count: int = 0
    student_count: int = 0


# ---------------- 专业 ----------------
class MajorBase(BaseModel):
    name: str = Field(max_length=120)
    code: str = Field(default="", max_length=40)
    level: str = "本科"
    duration: int = Field(default=4, ge=1, le=10)
    tuition: str = ""
    description: str = ""
    sort_order: int = 0
    is_active: bool = True


class MajorCreate(MajorBase):
    department_id: uuid.UUID


class MajorUpdate(BaseModel):
    name: str | None = None
    code: str | None = None
    level: str | None = None
    duration: int | None = Field(default=None, ge=1, le=10)
    tuition: str | None = None
    description: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None


class MajorOut(Timestamped, MajorBase):
    department_id: uuid.UUID
    department_name: str = ""


# ---------------- 宿舍楼 ----------------
class DormBase(BaseModel):
    name: str = Field(max_length=80)
    code: str = Field(default="", max_length=40)
    gender: str = "不限"
    floors: int = Field(default=6, ge=1, le=60)
    rooms: int = Field(default=0, ge=0)
    capacity: int = Field(default=0, ge=0)
    longitude: float | None = None
    latitude: float | None = None
    checkin_point_id: uuid.UUID | None = None
    description: str = ""
    sort_order: int = 0


class DormCreate(DormBase):
    campus_id: uuid.UUID


class DormUpdate(BaseModel):
    name: str | None = None
    code: str | None = None
    gender: str | None = None
    floors: int | None = None
    rooms: int | None = None
    capacity: int | None = None
    longitude: float | None = None
    latitude: float | None = None
    checkin_point_id: uuid.UUID | None = None
    description: str | None = None
    sort_order: int | None = None


class DormOut(Timestamped, DormBase):
    campus_id: uuid.UUID
    checkin_point_name: str = ""
    occupied: int = 0


# ---------------- 报到点 ----------------
class CheckinPointBase(BaseModel):
    name: str = Field(max_length=80)
    code: str = Field(default="", max_length=40)
    point_type: str = "general"
    address: str = ""
    longitude: float | None = None
    latitude: float | None = None
    open_time: str = ""
    contact: str = ""
    phone: str = ""
    description: str = ""
    sort_order: int = 0
    is_active: bool = True


class CheckinPointCreate(CheckinPointBase):
    campus_id: uuid.UUID


class CheckinPointUpdate(BaseModel):
    name: str | None = None
    code: str | None = None
    point_type: str | None = None
    address: str | None = None
    longitude: float | None = None
    latitude: float | None = None
    open_time: str | None = None
    contact: str | None = None
    phone: str | None = None
    description: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None


class CheckinPointOut(Timestamped, CheckinPointBase):
    campus_id: uuid.UUID


# ---------------- 平台：建校与学校列表 ----------------
class SchoolCampusIn(BaseModel):
    name: str = Field(default="主校区", max_length=80)
    code: str = Field(default="MAIN", max_length=40)
    address: str = ""
    longitude: float = Field(default=116.397428, ge=-180, le=180)
    latitude: float = Field(default=39.90923, ge=-90, le=90)
    zoom: int = Field(default=16, ge=3, le=20)
    # 有底图时地图页优先渲染底图，高德只作为无底图时的兜底
    map_provider: str = "amap"
    map_key: str = ""
    base_map_image: str = ""
    map_min_lng: float | None = Field(default=None, ge=-180, le=180)
    map_min_lat: float | None = Field(default=None, ge=-90, le=90)
    map_max_lng: float | None = Field(default=None, ge=-180, le=180)
    map_max_lat: float | None = Field(default=None, ge=-90, le=90)


class SchoolAdminIn(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8, max_length=64)
    name: str = Field(default="学校管理员", max_length=64)
    phone: str = ""


class SchoolCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=40, description="学校唯一代码，大写字母/数字/短横线")
    short_name: str = Field(default="", max_length=40)
    logo_url: str = ""
    intro: str = ""
    address: str = ""
    website: str = ""
    phone: str = ""
    email: str = ""
    theme_color: str = "#1E5EFF"
    welcome_text: str = ""
    hotline: str = ""
    report_start: date | None = None
    report_end: date | None = None
    contact_name: str = ""
    contact_phone: str = ""
    status: str = "active"
    campuses: list[SchoolCampusIn] = Field(default_factory=list)
    init_mode: str = Field(default="template", pattern="^(template|clone|blank)$")
    template_key: str = Field(default="comprehensive", max_length=30)
    clone_from_school_id: uuid.UUID | None = None
    admin: SchoolAdminIn | None = None

    @model_validator(mode="after")
    def _check(self):
        if not self.code.replace("-", "").isalnum():
            raise ValueError("学校代码只能包含字母、数字与短横线")
        if self.report_start and self.report_end and self.report_end < self.report_start:
            raise ValueError("报到结束日期不能早于开始日期")
        if self.init_mode == "clone" and self.clone_from_school_id is None:
            raise ValueError("克隆模式必须指定来源学校")
        if not self.campuses:
            self.campuses = [SchoolCampusIn()]
        return self


class SchoolListItem(SchoolOut):
    campus_count: int = 0
    student_count: int = 0
    department_count: int = 0
    document_count: int = 0
    flow_status: str = "none"
    last_active_at: str = ""


class PlatformStats(BaseModel):
    school_count: int = 0
    active_school_count: int = 0
    student_count: int = 0
    checked_in_count: int = 0
    checkin_rate: float = 0.0
    document_count: int = 0
    chunk_count: int = 0
