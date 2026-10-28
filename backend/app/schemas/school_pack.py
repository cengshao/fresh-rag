"""学校数据包 Schema：一个目录描述一所学校的全部可导入配置。

字段与 `SchoolCreate` / `FlowNodeIn` 对齐，便于直接构造现有服务所需对象。
数据包用 JSON + CSV，便于人工编辑、评审与 Git diff。
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Confidence = Literal["collected", "constructed", "pending"]


class PackCampus(BaseModel):
    name: str = Field(default="主校区", max_length=80)
    code: str = Field(default="MAIN", max_length=40)
    address: str = ""
    longitude: float = Field(default=116.397428, ge=-180, le=180)
    latitude: float = Field(default=39.90923, ge=-90, le=90)
    zoom: int = Field(default=16, ge=3, le=20)
    # 手绘/截图底图：随数据包一起导入，地图页优先使用
    base_map_image: str = ""
    map_min_lng: float | None = Field(default=None, ge=-180, le=180)
    map_min_lat: float | None = Field(default=None, ge=-90, le=90)
    map_max_lng: float | None = Field(default=None, ge=-180, le=180)
    map_max_lat: float | None = Field(default=None, ge=-90, le=90)


class PackAdmin(BaseModel):
    """meta.json 里声明的首任管理员。

    刻意不包含密码：数据包会进 Git，明文密码等于泄露。
    密码由导入方统一提供，未提供时后端随机生成并只在响应里返回一次。
    """

    username: str = Field(min_length=3, max_length=64)
    name: str = Field(default="", max_length=64)
    phone: str = ""


class PackMeta(BaseModel):
    """meta.json"""

    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=40)
    short_name: str = ""
    city: str = ""
    province: str = ""
    school_type: str = ""          # 综合/理工/医药/师范/财经/艺术
    website: str = ""
    address: str = ""
    intro: str = ""
    theme_color: str = "#1E5EFF"
    hotline: str = ""
    report_start: date | None = None
    report_end: date | None = None
    template_key: Literal["comprehensive", "medical", "arts"] = "comprehensive"
    campuses: list[PackCampus] = Field(default_factory=list)
    admin: PackAdmin | None = None
    # 字段级可信度：collected（公开信息）/ constructed（合理构造）/ pending（待学校确认）
    confidence: dict[str, Confidence] = Field(default_factory=dict)
    sources: dict[str, str] = Field(default_factory=dict)

    @field_validator("code")
    @classmethod
    def _code_pattern(cls, value: str) -> str:
        code = value.strip().upper()
        if not code.replace("-", "").isalnum():
            raise ValueError("学校代码只能包含字母、数字与短横线")
        return code

    @field_validator("campuses")
    @classmethod
    def _need_campus(cls, value: list[PackCampus]) -> list[PackCampus]:
        return value or [PackCampus()]


class PackDepartment(BaseModel):
    """departments.csv 的一行（院系重复出现即归组）"""

    department: str = Field(min_length=1, max_length=120)
    major: str = ""
    level: str = "本科"
    duration: int = 4


class PackDorm(BaseModel):
    """dorms.csv 的一行"""

    building: str = Field(min_length=1, max_length=80)
    code: str = ""
    gender: str = "不限"
    floors: int = Field(default=6, ge=1, le=30)
    rooms_per_floor: int = Field(default=6, ge=1, le=50)
    beds_per_room: int = Field(default=4, ge=1, le=8)


class PackFlow(BaseModel):
    """flow.json 的模板部分"""

    name: str = "新生报到流程"
    code: str = "freshman"
    version: int = 1
    description: str = ""
    nodes: list[dict[str, Any]] = Field(default_factory=list)


class PackPoint(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: str = "other"
    longitude: float = Field(ge=-180, le=180)
    latitude: float = Field(ge=-90, le=90)
    address: str = ""
    description: str = ""
    open_time: str = ""
    is_key_point: bool = False
    tags: list[str] = Field(default_factory=list)


class PackRoute(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    route_type: str = Field(default="walk", pattern="^(walk|shuttle|bus|drive)$")
    from_point: str
    to_point: str
    waypoints: list[dict[str, float]] = Field(default_factory=list)
    description: str = ""
    steps: list[str] = Field(default_factory=list)
    is_recommended: bool = True


class PackMap(BaseModel):
    """map.json"""

    points: list[PackPoint] = Field(default_factory=list)
    routes: list[PackRoute] = Field(default_factory=list)


class PackFaq(BaseModel):
    question: str = Field(min_length=2, max_length=200)
    answer: str = ""
    category: str = "综合"
    keywords: str = ""
    is_hot: bool = False


class PackStudent(BaseModel):
    student_no: str = Field(min_length=4, max_length=30)
    name: str = Field(min_length=1, max_length=40)
    gender: str = "女"
    department: str = ""
    major: str = ""
    class_name: str = ""
    phone: str = ""
    dorm_building: str = ""
    # 用于「名单激活」核对身份，入库时加密存储，不参与任何日志输出
    id_card: str = ""


class SchoolPack(BaseModel):
    """一所学校的完整数据包"""

    meta: PackMeta
    departments: list[PackDepartment] = Field(default_factory=list)
    dorms: list[PackDorm] = Field(default_factory=list)
    flow: PackFlow | None = None
    map: PackMap | None = None
    faqs: list[PackFaq] = Field(default_factory=list)
    students: list[PackStudent] = Field(default_factory=list)
    guide: str = ""                # 报到指南正文（写入知识库）
    path: str = ""                 # 来源目录，便于报错定位

    @property
    def code(self) -> str:
        return self.meta.code

    @property
    def main_campus(self) -> PackCampus:
        return self.meta.campuses[0]


class PackIssue(BaseModel):
    level: Literal["error", "warn", "pending"] = "error"
    section: str = ""
    item: str = ""
    message: str = ""


class PackValidation(BaseModel):
    code: str
    ok: bool = True
    issues: list[PackIssue] = Field(default_factory=list)
    stats: dict[str, int] = Field(default_factory=dict)

    @property
    def errors(self) -> list[PackIssue]:
        return [i for i in self.issues if i.level == "error"]

    @property
    def pendings(self) -> list[PackIssue]:
        return [i for i in self.issues if i.level in ("pending", "warn")]


class SectionResult(BaseModel):
    created: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0
    note: str = ""


class AdminCredential(BaseModel):
    """导入时创建的管理员账号，密码仅在此响应中出现一次。"""

    username: str
    password: str
    generated: bool = False


class ImportResult(BaseModel):
    code: str
    name: str = ""
    status: Literal["created", "updated", "skipped", "failed"] = "created"
    sections: dict[str, SectionResult] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    school_id: uuid.UUID | None = None
    admin: AdminCredential | None = None
