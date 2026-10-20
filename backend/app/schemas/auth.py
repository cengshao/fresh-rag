"""认证相关 Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class AdminLoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64, examples=["admin"])
    password: str = Field(min_length=6, max_length=128, examples=["Admin@12345"])
    remember: bool = False


class StudentLoginRequest(BaseModel):
    student_no: str = Field(min_length=4, max_length=40)
    password: str = Field(min_length=6, max_length=64)
    consent: bool = False


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    expires_in: int
    must_change_password: bool = False


class RefreshRequest(BaseModel):
    refresh_token: str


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
    checkin_status: str = "not_started"
    progress_percent: int = 0
