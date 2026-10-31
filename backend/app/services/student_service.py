"""新生档案相关公共逻辑。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.models import Material, Student, StudentFlowProgress, User
from app.schemas.student import StudentOut
from app.services.audit import log_action
from app.services.flow_service import ensure_progress_rows, refresh_student_percent


def _now() -> datetime:
    return datetime.now(UTC)


def student_to_out(
    student: Student, progress_percent: int | None = None
) -> StudentOut:
    data = StudentOut.model_validate(student)
    data.department_name = student.department.name if student.department else ""
    data.major_name = student.major.name if student.major else ""
    data.dorm_name = student.dorm.name if student.dorm else ""
    if progress_percent is not None:
        data.progress_percent = progress_percent
    return data


async def get_student(
    db: AsyncSession,
    student_id: uuid.UUID,
    school_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
) -> Student:
    stmt = select(Student).where(
        Student.id == student_id, Student.deleted_at.is_(None)
    )
    if school_id is not None:
        stmt = stmt.where(Student.school_id == school_id)
    # 院系级角色只能访问本院系新生；越权统一按"不存在"处理，避免探测
    if department_id is not None:
        stmt = stmt.where(Student.department_id == department_id)
    student = (await db.execute(stmt)).scalar_one_or_none()
    if student is None:
        raise NotFoundError("新生不存在")
    return student


async def review_material(
    db: AsyncSession,
    *,
    material_id: uuid.UUID,
    status: str,
    comment: str,
    reviewer: User,
    request: Request | None = None,
    school_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
) -> Material:
    stmt = select(Material).where(Material.id == material_id)
    if school_id is not None or department_id is not None:
        stmt = stmt.join(Student, Student.id == Material.student_id).where(
            Student.deleted_at.is_(None)
        )
    if school_id is not None:
        stmt = stmt.where(Student.school_id == school_id)
    if department_id is not None:
        stmt = stmt.where(Student.department_id == department_id)
    material = (await db.execute(stmt)).scalar_one_or_none()
    if material is None:
        raise NotFoundError("材料不存在")
    material.status = status
    material.review_comment = comment[:500]
    material.reviewed_by = reviewer.id
    material.reviewed_at = _now()
    await log_action(
        db, action="review_material", module="student", target=material.label,
        detail={"status": status, "student_id": str(material.student_id)},
        user=reviewer, request=request,
    )
    return material


async def review_node(
    db: AsyncSession,
    *,
    student: Student,
    node_id: uuid.UUID,
    status: str,
    reason: str,
    reviewer: User,
    request: Request | None = None,
) -> StudentFlowProgress:
    # 审核是写路径：历史学生可能尚未物化进度行
    await ensure_progress_rows(db, student)
    progress = (
        await db.execute(
            select(StudentFlowProgress).where(
                StudentFlowProgress.student_id == student.id,
                StudentFlowProgress.node_id == node_id,
            )
        )
    ).scalar_one_or_none()
    if progress is None:
        raise NotFoundError("该新生没有此环节的办理记录")
    if progress.status not in ("submitted", "verified", "rejected"):
        raise ValidationError("该环节尚未提交，无法审核")

    if status == "verified":
        materials = (
            await db.execute(
                select(Material).where(
                    Material.student_id == student.id, Material.node_id == node_id
                )
            )
        ).scalars().all()
        rejected = [m for m in materials if m.status == "rejected"]
        if rejected:
            raise ValidationError(
                f"仍有 {len(rejected)} 份材料未通过审核，请先处理材料"
            )
        progress.status = "verified"
        progress.verified_at = _now()
        progress.reject_reason = ""
    else:
        if not reason.strip():
            raise ValidationError("驳回时必须填写原因，便于新生修改")
        progress.status = "rejected"
        progress.reject_reason = reason[:500]

    progress.verifier_id = reviewer.id
    progress.verifier_name = reviewer.name or reviewer.username
    await log_action(
        db, action="review_node", module="student",
        target=f"{student.student_no}/{node_id}",
        detail={"status": status, "reason": reason}, user=reviewer, request=request,
    )
    await refresh_student_percent(db, student)
    return progress
