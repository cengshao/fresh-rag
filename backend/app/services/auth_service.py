"""认证业务逻辑：登录、锁定、令牌签发。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AuthError
from app.core.security import create_token, verify_password
from app.models import Student, User


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def authenticate_admin(db: AsyncSession, username: str, password: str) -> User:
    user = (
        await db.execute(select(User).where(User.username == username.strip()))
    ).scalar_one_or_none()
    if user is None:
        raise AuthError("用户名或密码错误")
    if not user.is_active:
        raise AuthError("账号已停用，请联系管理员")
    if user.locked_until and user.locked_until > _now():
        left = int((user.locked_until - _now()).total_seconds() // 60) + 1
        raise AuthError(f"账号已临时锁定，请 {left} 分钟后重试")
    if not verify_password(password, user.password_hash):
        user.failed_attempts += 1
        if user.failed_attempts >= settings.LOGIN_MAX_ATTEMPTS:
            user.locked_until = _now() + timedelta(seconds=settings.LOGIN_LOCK_SECONDS)
            user.failed_attempts = 0
        await db.flush()
        raise AuthError("用户名或密码错误")
    user.failed_attempts = 0
    user.locked_until = None
    user.last_login_at = _now()
    await db.flush()
    return user


async def authenticate_student(db: AsyncSession, student_no: str, password: str) -> Student:
    student = (
        await db.execute(select(Student).where(Student.student_no == student_no.strip()))
    ).scalar_one_or_none()
    if student is None or not student.is_active:
        raise AuthError("学号或密码错误")
    if not student.password_hash or not verify_password(password, student.password_hash):
        raise AuthError("学号或密码错误")
    student.last_login_at = _now()
    await db.flush()
    return student


def admin_tokens(user: User) -> dict:
    access = create_token(
        str(user.id),
        "access",
        {"scope": "admin", "role": user.role.code if user.role else ""},
    )
    refresh = create_token(str(user.id), "refresh", {"scope": "admin"})
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "must_change_password": user.must_change_password,
    }


def student_tokens(student: Student) -> dict:
    access = create_token(str(student.id), "access", {"scope": "student"})
    refresh = create_token(str(student.id), "refresh", {"scope": "student"})
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "must_change_password": student.must_change_password,
    }
