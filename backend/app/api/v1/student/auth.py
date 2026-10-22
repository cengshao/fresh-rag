"""学生端认证。"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_student
from app.core.exceptions import AuthError, ConsentRequiredError
from app.core.policies import CONSENT_VERSION
from app.core.security import (
    create_token, decode_token, hash_password, password_strength_error, verify_password,
)
from app.db.session import get_db
from app.models import School, Student
from app.schemas.auth import (
    ChangePasswordRequest, RefreshRequest, StudentLoginRequest, StudentMeResponse, TokenResponse,
)
from app.schemas.common import Message
from app.services.audit import client_ip, log_action
from app.services.auth_service import authenticate_student, school_brief, student_tokens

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
    student.last_login_at = datetime.now(timezone.utc)
    if student.consent_at is None:
        student.consent_at = datetime.now(timezone.utc)
    student.consent_version = CONSENT_VERSION
    school = await school_brief(db, student.school_id)
    await log_action(
        db, action="login", module="student_auth", target=student.student_no,
        student=student, request=request,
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


@router.post("/consent", response_model=Message, summary="个人信息处理告知同意")
async def consent(
    student: Student = Depends(get_current_student), db: AsyncSession = Depends(get_db)
) -> Message:
    db_student = (
        await db.execute(select(Student).where(Student.id == student.id))
    ).scalar_one()
    db_student.consent_at = db_student.consent_at or datetime.now(timezone.utc)
    db_student.consent_version = CONSENT_VERSION
    await db.commit()
    return Message(message="已记录同意")
