"""管理员账号与角色 Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import Timestamped


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=64)
    name: str = Field(default="", max_length=64)
    phone: str = ""
    email: str = ""
    role_id: uuid.UUID | None = None
    campus_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    is_active: bool = True


class UserUpdate(BaseModel):
    name: str | None = None
    phone: str | None = None
    email: str | None = None
    role_id: uuid.UUID | None = None
    campus_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    is_active: bool | None = None


class UserOut(Timestamped):
    username: str
    name: str = ""
    phone: str = ""
    email: str = ""
    is_active: bool = True
    is_superuser: bool = False
    role_id: uuid.UUID | None = None
    role_name: str = ""
    campus_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    last_login_at: datetime | None = None
    last_login_ip: str = ""


class ResetPasswordRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=64)


class RoleCreate(BaseModel):
    code: str = Field(min_length=2, max_length=50, pattern=r"^[a-z][a-z0-9_]*$")
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    permissions: list[str] = []


class RoleUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    permissions: list[str] | None = None


class RoleOut(Timestamped):
    code: str
    name: str
    description: str = ""
    is_builtin: bool = False
    permissions: list[dict] = []
    user_count: int = 0


class AuditLogOut(Timestamped):
    school_id: uuid.UUID | None = None
    school_name: str = ""
    username: str = ""
    actor_type: str = "admin"
    action: str = ""
    module: str = ""
    target: str = ""
    detail: dict = {}
    ip: str = ""
    success: bool = True
