"""依赖注入：数据库会话、当前用户、权限校验、当前新生。"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import (
    AuthError,
    PasswordChangeRequiredError,
    PermissionError_,
    SchoolSuspendedError,
)
from app.core.policies import USABLE_SCHOOL_STATUS
from app.core.security import decode_token, password_version
from app.core.token_store import is_revoked
from app.db.session import get_db
from app.models import School, Student, User

bearer_scheme = HTTPBearer(auto_error=False)

# 未改密时仍可访问的接口：查看本人信息、改密、登出、权限字典
_PASSWORD_CHANGE_WHITELIST = (
    f"{settings.API_V1_PREFIX}/admin/auth/me",
    f"{settings.API_V1_PREFIX}/admin/auth/change-password",
    f"{settings.API_V1_PREFIX}/admin/auth/logout",
    f"{settings.API_V1_PREFIX}/admin/auth/permissions",
)


def _password_change_allowed(path: str) -> bool:
    return path.rstrip("/") in _PASSWORD_CHANGE_WHITELIST


def _extract_token(request: Request, credentials: HTTPAuthorizationCredentials | None) -> str | None:
    if credentials and credentials.scheme.lower() == "bearer":
        return credentials.credentials
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return None


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> User:
    token = _extract_token(request, credentials)
    if not token:
        raise AuthError("缺少访问令牌")
    payload = decode_token(token, expect="access")
    if not payload:
        raise AuthError("访问令牌已失效，请重新登录")
    # 令牌按作用域隔离：学生端令牌即使能过签名校验，也不能访问管理端接口
    if payload.get("scope") != "admin":
        raise AuthError("登录状态无效，请重新登录")
    try:
        user_id = uuid.UUID(str(payload.get("sub")))
    except (ValueError, TypeError):
        raise AuthError("访问令牌格式错误") from None
    user = (
        await db.execute(
            select(User).where(User.id == user_id, User.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        raise AuthError("账号不存在或已被停用")
    # 改密后旧令牌立即失效
    if payload.get("pv") != password_version(user.password_hash):
        raise AuthError("密码已变更，请重新登录")
    # 登出/轮换后的令牌进入吊销表
    if await is_revoked(payload.get("jti")):
        raise AuthError("登录状态已失效，请重新登录")
    # 首次登录或被重置密码后，除白名单外一律先改密
    if (
        user.must_change_password
        and settings.ENFORCE_PASSWORD_CHANGE
        and not _password_change_allowed(request.url.path)
    ):
        raise PasswordChangeRequiredError()
    request.state.user = user
    request.state.token_payload = payload
    from app.core.log_context import set_actor_context

    set_actor_context(str(user.id), str(user.school_id or ""))
    return user


DEAN_ROLES = ("dept_admin", "counselor")


def scoped_department_id(user: User | None) -> uuid.UUID | None:
    """院系级角色（院系管理员、辅导员）只允许操作本院系数据。

    平台超管与学校管理员返回 None（全校可见）。
    """
    if user is None or user.is_superuser:
        return None
    role = user.role.code if user.role else ""
    if role in DEAN_ROLES and user.department_id:
        return user.department_id
    return None


def require_perms(*codes: str) -> Callable:
    """任一权限满足即放行；超级管理员直接通过。"""

    async def _checker(user: User = Depends(get_current_user)) -> User:
        granted = user.permission_codes
        if "*" in granted:
            return user
        if not any(code in granted for code in codes):
            raise PermissionError_(f"缺少操作权限：{' / '.join(codes)}")
        return user

    return _checker


async def get_current_student(
    request: Request,
    db: AsyncSession = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> Student:
    token = _extract_token(request, credentials)
    if not token:
        raise AuthError("请先登录")
    payload = decode_token(token, expect="access")
    if not payload or payload.get("typ") != "access" or payload.get("scope") != "student":
        raise AuthError("登录状态无效，请重新登录")
    try:
        student_id = uuid.UUID(str(payload.get("sub")))
    except (ValueError, TypeError):
        raise AuthError("登录状态无效，请重新登录") from None
    row = (
        await db.execute(
            select(Student, School.status)
            .join(School, School.id == Student.school_id)
            .where(Student.id == student_id, Student.deleted_at.is_(None))
        )
    ).first()
    if row is None:
        raise AuthError("账号不存在或已被停用")
    student, school_status = row
    if not student.is_active:
        raise AuthError("账号不存在或已被停用")
    if payload.get("pv") != password_version(student.password_hash):
        raise AuthError("密码已变更，请重新登录")
    if await is_revoked(payload.get("jti")):
        raise AuthError("登录状态已失效，请重新登录")
    if school_status not in USABLE_SCHOOL_STATUS:
        raise SchoolSuspendedError()
    request.state.student = student
    request.state.token_payload = payload
    from app.core.log_context import set_actor_context

    set_actor_context(str(student.id), str(student.school_id))
    return student


async def get_optional_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> User | None:
    try:
        return await get_current_user(request, db, credentials)
    except AuthError:
        return None
