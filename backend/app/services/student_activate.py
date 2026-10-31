"""新生账号激活：认领名单里的学号并自设密码。

安全要点：
1. 只允许「名单已导入且未激活」的学生；学号不在名单里一律拒绝；
2. 身份证只比对后 6 位，解密失败或名单缺失时给同类提示，避免被用来探测；
3. 姓名与身份证同时校验，防止「知道学号就能抢注」；
4. 已激活的账号不允许再次激活（否则知道身份证就能改别人密码）。
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthError, ConflictError, ValidationError
from app.core.policies import CONSENT_VERSION
from app.core.security import decrypt_field, hash_password, password_strength_error
from app.models import Student
from app.services.auth_service import _assert_school_usable

# 姓名与身份证的错误合并成一条，避免被逐项试探
MISMATCH_HINT = "姓名或身份证后 6 位与录取名单不一致，请核对后重试"


def _normalize_name(raw: str) -> str:
    return "".join(raw.split())


def _last6(value: str) -> str:
    return value.strip().upper()[-6:]


async def activate_student(
    db: AsyncSession,
    *,
    school_id: uuid.UUID,
    student_no: str,
    name: str,
    id_card_last6: str,
    password: str,
) -> Student:
    """校验并激活；成功返回已写入新密码的学生对象（提交由调用方负责）。"""
    await _assert_school_usable(db, school_id)

    student_no = student_no.strip()
    student = (
        await db.execute(
            select(Student).where(
                Student.school_id == school_id,
                Student.student_no == student_no,
                Student.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if student is None:
        raise ValidationError("该学号不在本校新生名单中，请联系辅导员核对学号")
    if not student.is_active:
        raise AuthError("账号已停用，请联系学校")
    if student.activated_at is not None:
        raise ConflictError("账号已激活，请直接登录；忘记密码请联系管理员重置")

    if _normalize_name(name) != _normalize_name(student.name):
        raise ValidationError(MISMATCH_HINT)

    stored = decrypt_field(student.id_card_encrypted)
    if not stored:
        raise ValidationError("名单中缺少身份证信息，请联系管理员补充后再激活")
    if _last6(stored) != _last6(id_card_last6):
        raise ValidationError(MISMATCH_HINT)

    err = password_strength_error(password)
    if err:
        raise ValidationError(err)

    now = datetime.now(UTC)
    student.password_hash = await asyncio.to_thread(hash_password, password)
    student.must_change_password = False
    student.activated_at = now
    student.consent_at = student.consent_at or now
    student.consent_version = CONSENT_VERSION
    # 激活是写路径：此时物化进度行，后续首页/流程 GET 才能保持只读
    from app.services.flow_service import ensure_progress_rows

    await ensure_progress_rows(db, student)
    await db.flush()
    return student
