"""认证相关 Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ORMModel


class AdminLoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64, examples=["admin"])
    password: str = Field(min_length=6, max_length=128, examples=["Admin@12345"])
    remember: bool = False

    @field_validator("username")
    @classmethod
    def _clean_username(cls, value: str) -> str:
        """账号去掉首尾空白；中间出现空白直接拒绝，避免「admin 」这类难以排查的登录失败。"""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("请输入管理员账号")
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("管理员账号不能包含空格")
        return cleaned

    @field_validator("password")
    @classmethod
    def _reject_blank_password(cls, value: str) -> str:
        # 密码允许包含空格，但全空白显然是误触
        if not value.strip():
            raise ValueError("请输入登录密码")
        return value


class StudentLoginRequest(BaseModel):
    school_id: uuid.UUID | None = Field(default=None, description="所属学校；多校平台必填")
    student_no: str = Field(min_length=4, max_length=40)
    password: str = Field(min_length=6, max_length=64)
    consent: bool = False
    consent_version: str = Field(default="", description="已阅读并同意的告知版本号")

    @field_validator("student_no")
    @classmethod
    def _clean_student_no(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("请输入学号")
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("学号不能包含空格")
        return cleaned


class StudentActivateRequest(BaseModel):
    """名单激活：用学号 + 姓名 + 身份证后 6 位认领账号并自设密码。"""

    school_id: uuid.UUID = Field(description="所属学校")
    student_no: str = Field(min_length=4, max_length=40)
    name: str = Field(min_length=2, max_length=40, description="与录取名单一致的姓名")
    id_card_last6: str = Field(min_length=6, max_length=6, description="身份证后 6 位")
    password: str = Field(min_length=8, max_length=64)
    consent: bool = False
    consent_version: str = Field(default="", description="已阅读并同意的告知版本号")


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    expires_in: int
    must_change_password: bool = False
    # 多校相关
    school_id: uuid.UUID | None = None
    school_name: str = ""
    school_status: str = ""
    is_platform_admin: bool = False
    need_school_select: bool = False


class RefreshRequest(BaseModel):
    # Cookie 模式下允许为空，由 HttpOnly Cookie 提供
    refresh_token: str = ""


class LogoutRequest(BaseModel):
    """登出时可选携带 refresh token；旧前端不传也能正常登出。"""

    refresh_token: str = ""


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(min_length=6, max_length=128)
    new_password: str = Field(min_length=8, max_length=64)


class RoleBrief(ORMModel):
    id: uuid.UUID
    code: str
    name: str


class MeResponse(ORMModel):
    id: uuid.UUID
    username: str
    name: str
    phone: str = ""
    email: str = ""
    avatar: str = ""
    is_superuser: bool = False
    is_platform_admin: bool = False
    must_change_password: bool = False
    school_id: uuid.UUID | None = None
    school_name: str = ""
    campus_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    role: RoleBrief | None = None
    permissions: list[str] = []
    last_login_at: datetime | None = None


class StudentMeResponse(ORMModel):
    id: uuid.UUID
    student_no: str
    name: str
    phone: str = ""
    email: str = ""
    gender: str = ""
    class_name: str = ""
    room_no: str = ""
    bed_no: str = ""
    campus_id: uuid.UUID | None = None
    department_name: str = ""
    major_name: str = ""
    dorm_name: str = ""
    must_change_password: bool = False
    activated_at: datetime | None = None
    checkin_status: str = "not_started"
    progress_percent: int = 0
    # 学生端据此应用校色（theme_color），避免前端再打一次接口
    school: dict = {}
