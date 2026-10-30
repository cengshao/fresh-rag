"""学生端认证。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import get_current_student
from app.core.exceptions import AuthError, ConsentRequiredError, RateLimitError
from app.core.limiter import allow
from app.core.netutil import resolve_client_ip
from app.core.policies import CONSENT_VERSION
from app.core.security import (
    decode_token,
    hash_password,
    password_strength_error,
    password_version,
    token_ttl_seconds,
    verify_password,
)
from app.core.token_store import is_revoked, revoke
from app.db.session import get_db
from app.models import School, Student
from app.schemas.auth import (
    ChangePasswordRequest,
    LogoutRequest,
    RefreshRequest,
    StudentActivateRequest,
    StudentLoginRequest,
    StudentMeResponse,
    TokenResponse,
)
from app.schemas.common import Message
from app.services.audit import log_action
from app.services.auth_service import (
    authenticate_student,
    revoke_refresh_token,
    school_brief,
    student_tokens,
)
from app.services.student_activate import activate_student

router = APIRouter(prefix="/auth", tags=["学生端-认证"])


async def _me_payload(db: AsyncSession, student: Student) -> StudentMeResponse:
    data = StudentMeResponse.model_validate(student)
    data.department_name = student.department.name if student.department else ""
    data.major_name = student.major.name if student.major else ""
    data.dorm_name = student.dorm.name if student.dorm else ""
    school = (
        await db.execute(select(School).where(School.id == student.school_id))
    ).scalar_one_or_none()
    if school is not None:
        data.school = {
            "id": str(school.id),
            "name": school.name,
            "short_name": school.short_name,
            "theme_color": school.theme_color or "#1E5EFF",
        }
    return data


@router.post("/login", response_model=TokenResponse, summary="新生登录")
async def login(
    payload: StudentLoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    student = await authenticate_student(
        db, payload.school_id, payload.student_no, payload.password
    )
    # 告知同意校验：未勾选或版本已更新时拒绝登录，前端据此弹出全文
    if not payload.consent:
        raise ConsentRequiredError(detail={"version": CONSENT_VERSION})
    if payload.consent_version and payload.consent_version != CONSENT_VERSION:
        raise ConsentRequiredError(
            "个人信息处理告知已更新，请重新阅读并同意",
            detail={"version": CONSENT_VERSION, "accepted": payload.consent_version},
        )
    student.last_login_at = datetime.now(UTC)
    if student.consent_at is None:
        student.consent_at = datetime.now(UTC)
    student.consent_version = CONSENT_VERSION
    school = await school_brief(db, student.school_id)
    await log_action(
        db, action="login", module="student_auth", target=student.student_no,
        student=student, request=request,
    )
    await db.commit()
    return TokenResponse(**student_tokens(student, school))


@router.post("/activate", response_model=TokenResponse, summary="新生账号激活（认领名单）")
async def activate(
    payload: StudentActivateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """用学号 + 姓名 + 身份证后 6 位认领名单中的账号，并设置自己的密码。"""
    if not payload.consent:
        raise ConsentRequiredError(detail={"version": CONSENT_VERSION})
    if payload.consent_version and payload.consent_version != CONSENT_VERSION:
        raise ConsentRequiredError(
            "个人信息处理告知已更新，请重新阅读并同意",
            detail={"version": CONSENT_VERSION, "accepted": payload.consent_version},
        )

    # 按 IP + 学号限流：身份证后 6 位只有 100 万种可能，不限流可以穷举
    if not await allow(
        f"activate:{resolve_client_ip(request)}:{payload.student_no.strip()}",
        settings.ACTIVATE_RATE_LIMIT_PER_MINUTE,
    ):
        raise RateLimitError("尝试次数过多，请 1 分钟后再试")

    student = await activate_student(
        db,
        school_id=payload.school_id,
        student_no=payload.student_no,
        name=payload.name,
        id_card_last6=payload.id_card_last6,
        password=payload.password,
    )
    school = await school_brief(db, student.school_id)
    await log_action(
        db, action="activate_account", module="student_auth", target=student.student_no,
        detail={"method": "self_activate"}, student=student, request=request,
    )
    await db.commit()
    return TokenResponse(**student_tokens(student, school))


@router.post("/refresh", response_model=TokenResponse, summary="刷新令牌")
async def refresh(payload: RefreshRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    data = decode_token(payload.refresh_token, expect="refresh")
    if not data or data.get("scope") != "student":
        raise AuthError("刷新令牌无效，请重新登录")
    student = (
        await db.execute(select(Student).where(Student.id == uuid.UUID(str(data["sub"]))))
    ).scalar_one_or_none()
    if student is None or not student.is_active:
        raise AuthError("账号不存在或已停用")
    if data.get("pv") != password_version(student.password_hash):
        raise AuthError("密码已变更，请重新登录")
    if await is_revoked(data.get("jti")):
        raise AuthError("刷新令牌已失效，请重新登录")
    await revoke(data.get("jti"), token_ttl_seconds(data))
    school = await school_brief(db, student.school_id)
    return TokenResponse(**student_tokens(student, school))


@router.get("/me", response_model=StudentMeResponse, summary="当前新生信息")
async def me(
    student: Student = Depends(get_current_student), db: AsyncSession = Depends(get_db)
):
    return await _me_payload(db, student)


@router.post("/change-password", response_model=Message, summary="修改密码")
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
) -> Message:
    if not verify_password(payload.old_password, student.password_hash):
        raise AuthError("原密码不正确")
    err = password_strength_error(payload.new_password)
    if err:
        raise AuthError(err)
    if payload.old_password == payload.new_password:
        raise AuthError("新密码不能与原密码相同")
    db_student = (
        await db.execute(select(Student).where(Student.id == student.id))
    ).scalar_one()
    db_student.password_hash = hash_password(payload.new_password)
    db_student.must_change_password = False
    await log_action(
        db, action="change_password", module="student_auth", student=student, request=request
    )
    await db.commit()
    return Message(message="密码修改成功")


@router.post("/logout", response_model=Message, summary="退出登录")
async def logout(
    request: Request,
    payload: LogoutRequest | None = Body(default=None),
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
) -> Message:
    # 学生端没有 refresh Cookie，refresh token 由请求体传入；旧前端不传也能登出
    await revoke_refresh_token(
        payload.refresh_token if payload else "",
        scope="student",
        subject=str(student.id),
        password_hash=student.password_hash,
    )
    token_payload = getattr(request.state, "token_payload", None) or {}
    await revoke(token_payload.get("jti"), token_ttl_seconds(token_payload))
    await log_action(
        db, action="logout", module="student_auth", target=student.student_no,
        student=student, request=request,
    )
    await db.commit()
    return Message(message="已退出登录")


@router.post("/consent", response_model=Message, summary="个人信息处理告知同意")
async def consent(
    student: Student = Depends(get_current_student), db: AsyncSession = Depends(get_db)
) -> Message:
    db_student = (
        await db.execute(select(Student).where(Student.id == student.id))
    ).scalar_one()
    db_student.consent_at = db_student.consent_at or datetime.now(UTC)
    db_student.consent_version = CONSENT_VERSION
    await db.commit()
    return Message(message="已记录同意")
