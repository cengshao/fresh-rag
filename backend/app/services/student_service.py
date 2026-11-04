"""新生档案相关公共逻辑。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.models import FlowNode, Material, Student, StudentFlowProgress, User
from app.schemas.student import StudentOut
from app.services.audit import log_action
from app.services.flow_service import ensure_progress_rows, refresh_student_percent
from app.services.message import send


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


async def _mark_verified(
    db: AsyncSession, progress: StudentFlowProgress, reviewer: User | None
) -> None:
    progress.status = "verified"
    progress.verified_at = _now()
    progress.reject_reason = ""
    if reviewer is not None:
        progress.verifier_id = reviewer.id
        progress.verifier_name = reviewer.name or reviewer.username


async def _notify_student(
    db: AsyncSession, student: Student, node: FlowNode, title: str, body: str, sender: str
) -> None:
    """环节状态变化时给新生发一条站内信，首页角标与消息中心同源。"""
    await send(
        db,
        school_id=student.school_id,
        title=title[:120],
        body=body,
        audience="student",
        student_id=student.id,
        category="todo",
        link_type="flow",
        link_id=str(node.id),
        sender_name=sender or "迎新助手",
        is_auto=True,
    )


async def _sync_node_after_material_review(
    db: AsyncSession, material: Material, status: str, comment: str, reviewer: User
) -> None:
    """材料审核结果联动环节状态。

    用户视角的「审核通过」就是材料审核：必填材料全部通过后，环节应直接核验通过，
    否则新生会一直停在「待核验」，后续环节永远解锁不了。
    """
    if material.node_id is None:
        return
    node = await db.get(FlowNode, material.node_id)
    if node is None or not node.need_verify:
        return
    specs = [m for m in (node.required_materials or []) if m.get("required", True)]
    if not specs:
        return
    student = await db.get(Student, material.student_id)
    if student is None:
        return
    progress = (
        await db.execute(
            select(StudentFlowProgress).where(
                StudentFlowProgress.student_id == student.id,
                StudentFlowProgress.node_id == node.id,
            )
        )
    ).scalar_one_or_none()
    if progress is None:
        return

    materials = (
        await db.execute(
            select(Material).where(
                Material.student_id == student.id, Material.node_id == node.id
            )
        )
    ).scalars().all()
    # 同一材料项可能先被驳回再重新上传，只看该项最新的一份
    latest: dict[str, Material] = {}
    for row in sorted(materials, key=lambda m: (m.created_at or _now(), str(m.id))):
        latest[row.material_key] = row

    required_keys = [str(spec.get("key") or "") for spec in specs]
    is_required_key = material.material_key in required_keys

    if status == "rejected" and is_required_key and progress.status in ("submitted", "verified"):
        progress.status = "rejected"
        progress.reject_reason = (
            f"「{material.label}」未通过审核：{comment.strip()}，请重新上传后再次提交"
            if comment.strip()
            else f"「{material.label}」未通过审核，请重新上传后再次提交"
        )
        await refresh_student_percent(db, student)
        await _notify_student(
            db, student, node,
            title=f"「{node.name}」材料被驳回",
            body=progress.reject_reason,
            sender=reviewer.name or reviewer.username,
        )
        return

    if progress.status != "submitted":
        return
    unfinished = [
        key for key in required_keys
        if key and (latest.get(key) is None or latest[key].status != "approved")
    ]
    if unfinished:
        return
    await _mark_verified(db, progress, reviewer)
    await refresh_student_percent(db, student)
    await _notify_student(
        db, student, node,
        title=f"「{node.name}」已通过核验",
        body="材料审核已全部通过，该环节已完成，可以继续办理下一步。",
        sender=reviewer.name or reviewer.username,
    )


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
    await _sync_node_after_material_review(db, material, status, comment, reviewer)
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

    node = await db.get(FlowNode, node_id)

    if status == "verified":
        materials = (
            await db.execute(
                select(Material).where(
                    Material.student_id == student.id, Material.node_id == node_id
                )
            )
        ).scalars().all()
        # 同一材料项可能被驳回后重新上传，只看最新一份
        latest: dict[str, Material] = {}
        for row in sorted(materials, key=lambda m: (m.created_at or _now(), str(m.id))):
            latest[row.material_key] = row

        specs = [
            spec
            for spec in ((node.required_materials if node else []) or [])
            if spec.get("required", True)
        ]
        missing: list[str] = []
        pending: list[str] = []
        rejected: list[str] = []
        for spec in specs:
            key = str(spec.get("key") or "")
            label = str(spec.get("label") or key)
            row = latest.get(key)
            if row is None:
                missing.append(label)
            elif row.status == "pending":
                pending.append(label)
            elif row.status == "rejected":
                rejected.append(label)

        # 材料没审完就核验通过，学生端会出现「环节已通过、材料待审核」的矛盾状态
        if missing:
            raise ValidationError(f"「{missing[0]}」还没上传，无法核验通过")
        if pending:
            raise ValidationError(
                f"「{pending[0]}」等 {len(pending)} 份材料还在待审核，"
                "请先在材料区审核；全部通过后环节会自动核验"
            )
        if rejected:
            raise ValidationError(
                f"「{rejected[0]}」等 {len(rejected)} 份材料未通过审核，请先处理材料"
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
    if node is not None:
        if status == "verified":
            await _notify_student(
                db, student, node,
                title=f"「{node.name}」已通过核验",
                body="该环节已完成，可以继续办理下一步。",
                sender=reviewer.name or reviewer.username,
            )
        else:
            await _notify_student(
                db, student, node,
                title=f"「{node.name}」被驳回",
                body=reason.strip() or "请按驳回意见修改后重新提交。",
                sender=reviewer.name or reviewer.username,
            )
    await refresh_student_percent(db, student)
    return progress
