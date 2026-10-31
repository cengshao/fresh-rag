"""认证业务逻辑：登录、锁定、令牌签发（含租户声明）。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import TypeVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AuthError, SchoolSuspendedError
from app.core.policies import USABLE_SCHOOL_STATUS
from app.core.security import (
    create_token,
    decode_token,
    password_version,
    token_ttl_seconds,
    verify_password,
)
from app.core.token_store import is_revoked, revoke
from app.db.session import SessionFactory
from app.models import School, Student, User

_AccountT = TypeVar("_AccountT", User, Student)


def _now() -> datetime:
    return datetime.now(UTC)


async def _assert_school_usable(db: AsyncSession, school_id: uuid.UUID) -> School:
    school = (
        await db.execute(select(School).where(School.id == school_id))
    ).scalar_one_or_none()
    if school is None:
        raise AuthError("所属学校不存在，请联系平台管理员")
    if school.status not in USABLE_SCHOOL_STATUS:
        raise SchoolSuspendedError()
    return school


async def _record_login_failure(model: type[_AccountT], subject_id: uuid.UUID) -> None:
    """失败计数必须独立提交，不能跟着登录异常一起回滚。"""
    async with SessionFactory() as db:
        account = (
            await db.execute(
                select(model).where(model.id == subject_id).with_for_update()
            )
        ).scalar_one_or_none()
        if account is None:
            return
        account.failed_attempts += 1
        if account.failed_attempts >= settings.LOGIN_MAX_ATTEMPTS:
            account.locked_until = _now() + timedelta(seconds=settings.LOGIN_LOCK_SECONDS)
            account.failed_attempts = 0
        await db.commit()


def _raise_if_locked(account: User | Student) -> None:
    locked = account.locked_until
    if locked is not None and locked.tzinfo is None:
        locked = locked.replace(tzinfo=UTC)
    if locked and locked > _now():
        left = int((locked - _now()).total_seconds() // 60) + 1
        raise AuthError(f"账号已临时锁定，请 {left} 分钟后重试")


def _mark_login_success(account: User | Student) -> None:
    account.failed_attempts = 0
    account.locked_until = None
    account.last_login_at = _now()


async def authenticate_admin(db: AsyncSession, username: str, password: str) -> User:
    user = (
        await db.execute(
            select(User).where(
                User.username == username.strip(), User.deleted_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    if user is None:
        raise AuthError("用户名或密码错误")
    if not user.is_active:
        raise AuthError("账号已停用，请联系管理员")
    _raise_if_locked(user)
    if not verify_password(password, user.password_hash):
        await _record_login_failure(User, user.id)
        raise AuthError("用户名或密码错误")

    # 学校管理员登录时校验学校状态
    if user.school_id is not None:
        await _assert_school_usable(db, user.school_id)

    _mark_login_success(user)
    await db.flush()
    return user


async def authenticate_student(
    db: AsyncSession, school_id: uuid.UUID | None, student_no: str, password: str
) -> Student:
    if school_id is None:
        raise AuthError("请先选择学校")
    await _assert_school_usable(db, school_id)
    student = (
        await db.execute(
            select(Student).where(
                Student.school_id == school_id,
                Student.student_no == student_no.strip(),
                Student.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if student is None or not student.is_active:
        # 该学号可能在别的学校：不泄露具体学校，只提示检查学校选择
        elsewhere = (
            await db.execute(select(Student.id).where(Student.student_no == student_no.strip()))
        ).first()
        if elsewhere is not None:
            raise AuthError("该学号不属于所选学校，请返回上一步确认学校是否选对")
        raise AuthError("学号或密码错误，请检查学号与初始密码（学号后 6 位 + Qm）")
    _raise_if_locked(student)
    if not student.password_hash or not verify_password(password, student.password_hash):
        await _record_login_failure(Student, student.id)
        raise AuthError("学号或密码错误，请检查学号与初始密码（学号后 6 位 + Qm）")
    # 放在密码校验之后：未持有密码的人不应得知账号是否已激活
    if settings.STUDENT_REQUIRE_ACTIVATION and student.activated_at is None:
        raise AuthError("账号尚未激活，请先在登录页点击「激活账号」")
    _mark_login_success(student)
    await db.flush()
    return student


async def school_brief(db: AsyncSession, school_id: uuid.UUID | None) -> School | None:
    if school_id is None:
        return None
    return (
        await db.execute(select(School).where(School.id == school_id))
    ).scalar_one_or_none()


async def revoke_refresh_token(
    raw: str, *, scope: str, subject: str, password_hash: str
) -> bool:
    """吊销属于当前账号的 refresh token。

    只校验通过签名、scope、sub 与密码指纹的令牌才进入吊销表，避免拿别人的
    refresh token 把对方踢下线（拒绝服务）。返回是否真正吊销。
    """
    if not raw:
        return False
    data = decode_token(raw, expect="refresh")
    if not data or data.get("scope") != scope:
        return False
    if str(data.get("sub") or "") != subject:
        return False
    if data.get("pv") != password_version(password_hash):
        return False
    await revoke(data.get("jti"), token_ttl_seconds(data))
    return True


async def rotate_refresh_token(
    db: AsyncSession, raw: str, *, scope: str, model: type[_AccountT]
) -> tuple[dict, _AccountT]:
    """校验并轮换 refresh token：旧 jti 立即作废，重放会被拒绝。"""
    data = decode_token(raw, expect="refresh")
    if not data or data.get("scope") != scope:
        raise AuthError("刷新令牌无效，请重新登录")
    try:
        subject_id = uuid.UUID(str(data["sub"]))
    except (KeyError, ValueError, TypeError):
        raise AuthError("刷新令牌无效，请重新登录") from None
    account = (
        await db.execute(select(model).where(model.id == subject_id))
    ).scalar_one_or_none()
    if account is None or not account.is_active:
        raise AuthError("账号不存在或已停用")
    # 改密后旧刷新令牌必须失效，否则「改密踢下线」可被绕过
    if data.get("pv") != password_version(account.password_hash):
        raise AuthError("密码已变更，请重新登录")
    if await is_revoked(data.get("jti")):
        raise AuthError("刷新令牌已失效，请重新登录")
    await revoke(data.get("jti"), token_ttl_seconds(data))
    return data, account


def _token_pair(
    account: User | Student,
    claims: dict,
    school: School | None,
    *,
    is_platform_admin: bool,
    need_school_select: bool,
) -> dict:
    access = create_token(str(account.id), "access", claims)
    refresh = create_token(str(account.id), "refresh", claims)
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "must_change_password": account.must_change_password,
        "school_id": account.school_id,
        "school_name": school.name if school else "",
        "school_status": school.status if school else "",
        "is_platform_admin": is_platform_admin,
        "need_school_select": need_school_select,
    }


def admin_tokens(user: User, school: School | None = None) -> dict:
    claims = {
        "scope": "admin",
        "role": user.role.code if user.role else "",
        "sid": str(user.school_id) if user.school_id else "",
        "pv": password_version(user.password_hash),
    }
    is_platform = user.is_superuser and user.school_id is None
    # 平台超管需要先选学校才能进入租户页面
    return _token_pair(
        user, claims, school,
        is_platform_admin=is_platform, need_school_select=is_platform,
    )


def student_tokens(student: Student, school: School | None = None) -> dict:
    claims = {
        "scope": "student",
        "sid": str(student.school_id),
        "pv": password_version(student.password_hash),
    }
    return _token_pair(
        student, claims, school,
        is_platform_admin=False, need_school_select=False,
    )
