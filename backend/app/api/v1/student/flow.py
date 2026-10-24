"""学生端—报到流程办理。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import get_current_student
from app.core.exceptions import NotFoundError, ValidationError
from app.db.session import get_db
from app.models import FlowNode, Material, Student, StudentFlowProgress
from app.schemas.common import Message
from app.schemas.student import MaterialOut, ProgressItem, ProgressOverview, SubmitNodeRequest
from app.services.audit import log_action
from app.services.files import guess_media_type, resolve_upload_path, to_relative_path
from app.services.flow_service import build_progress, refresh_student_percent

router = APIRouter(prefix="/flow", tags=["学生端-报到流程"])


def _now() -> datetime:
    return datetime.now(UTC)


async def _resolve_node(db: AsyncSession, student: Student, node_id: uuid.UUID) -> tuple[FlowNode, StudentFlowProgress, ProgressOverview]:
    overview = await build_progress(db, student)
    item = next((i for i in overview.items if i.node_id == node_id), None)
    if item is None:
        raise NotFoundError("该环节不属于你的报到流程")
    node = (await db.execute(select(FlowNode).where(FlowNode.id == node_id))).scalar_one()
    progress = (
        await db.execute(
            select(StudentFlowProgress).where(
                StudentFlowProgress.student_id == student.id,
                StudentFlowProgress.node_id == node_id,
            )
        )
    ).scalar_one_or_none()
    if progress is None:
        raise NotFoundError("环节记录不存在，请联系辅导员")
    return node, progress, overview


@router.get("", response_model=ProgressOverview, summary="我的报到流程")
async def my_flow(
    student: Student = Depends(get_current_student), db: AsyncSession = Depends(get_db)
) -> ProgressOverview:
    overview = await build_progress(db, student)
    materials = (
        await db.execute(select(Material).where(Material.student_id == student.id))
    ).scalars().all()
    counts: dict[uuid.UUID, int] = {}
    for m in materials:
        if m.node_id:
            counts[m.node_id] = counts.get(m.node_id, 0) + 1
    for item in overview.items:
        item.material_count = counts.get(item.node_id, 0)
    student.progress_percent = overview.percent
    await db.commit()
    return overview


@router.get("/{node_id}", response_model=ProgressItem, summary="环节详情")
async def node_detail(
    node_id: uuid.UUID,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
) -> ProgressItem:
    node, progress, overview = await _resolve_node(db, student, node_id)
    item = next(i for i in overview.items if i.node_id == node_id)
    uploaded = (
        await db.execute(
            select(Material).where(
                Material.node_id == node_id, Material.student_id == student.id
            )
        )
    ).scalars().all()
    item.material_count = len(uploaded)
    item.form_data = progress.form_data or {}
    await db.commit()
    return item


@router.post("/{node_id}/submit", response_model=ProgressOverview, summary="提交环节")
async def submit_node(
    node_id: uuid.UUID,
    payload: SubmitNodeRequest,
    request: Request,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    node, progress, _ = await _resolve_node(db, student, node_id)
    if progress.status in ("submitted", "verified", "completed"):
        raise ValidationError("该环节已提交，无需重复操作")

    overview = await build_progress(db, student)
    item = next(i for i in overview.items if i.node_id == node_id)
    if item.blocked_by:
        raise ValidationError(f"请先完成前置环节：{item.blocked_by}")

    # 必填材料校验
    required = [m for m in (node.required_materials or []) if m.get("required", True)]
    if required:
        uploaded = (
            await db.execute(
                select(Material).where(
                    Material.student_id == student.id, Material.node_id == node_id
                )
            )
        ).scalars().all()
        uploaded_keys = {m.material_key for m in uploaded if m.status != "rejected"}
        missing = [m.get("label") or m.get("key") for m in required if m.get("key") not in uploaded_keys]
        if missing:
            raise ValidationError(f"请先上传必填材料：{'、'.join(str(x) for x in missing)}")

    # 表单必填校验
    form_data = payload.form_data or {}
    for field in node.form_fields or []:
        if field.get("required") and not str(form_data.get(field.get("key"), "")).strip():
            raise ValidationError(f"请填写「{field.get('label')}」")

    progress.form_data = form_data
    progress.remark = payload.remark[:500]
    progress.submitted_at = _now()
    progress.reject_reason = ""
    if node.need_verify:
        progress.status = "submitted"
    else:
        progress.status = "completed"

    await log_action(
        db, action="submit_node", module="student_flow", target=node.name,
        detail={"node_id": str(node_id), "status": progress.status},
        student=student, request=request,
    )
    await refresh_student_percent(db, student)
    updated = await build_progress(db, student)
    await db.commit()
    return updated


@router.post("/{node_id}/materials", response_model=MaterialOut, summary="上传材料")
async def upload_material(
    node_id: uuid.UUID,
    request: Request,
    material_key: str = Form(...),
    label: str = Form(""),
    file: UploadFile = File(...),
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    node, progress, _ = await _resolve_node(db, student, node_id)
    if progress.status in ("verified", "completed"):
        raise ValidationError("该环节已通过，不能再上传材料")

    suffix = Path(file.filename or "").suffix.lower()
    allowed = settings.allowed_image_ext | {".pdf"}
    if suffix not in allowed:
        raise ValidationError(f"仅支持图片或 PDF，当前类型 {suffix}")
    blob = await file.read()
    if len(blob) > 8 * 1024 * 1024:
        raise ValidationError("单个文件不能超过 8MB")
    if not blob:
        raise ValidationError("文件为空")

    material_id = uuid.uuid4()
    target_dir = settings.upload_path / "materials" / str(student.id)
    target_dir.mkdir(parents=True, exist_ok=True)
    safe = f"{material_id.hex}{suffix}"
    stored_path = target_dir / safe
    stored_path.write_bytes(blob)

    spec = next(
        (m for m in (node.required_materials or []) if m.get("key") == material_key), {}
    )
    material = Material(
        id=material_id,
        student_id=student.id,
        node_id=node_id,
        material_key=material_key,
        label=(label or spec.get("label") or material_key)[:120],
        file_name=(file.filename or safe)[:255],
        file_path=to_relative_path(stored_path),
        file_size=len(blob),
        # 不采信客户端 Content-Type：按扩展名推导，避免上传 .png 却声明 text/html 造成存储型 XSS
        mime=guess_media_type(stored_path, "application/octet-stream"),
        status="pending",
    )
    db.add(material)
    if progress.status == "rejected":
        progress.status = "in_progress"
    await log_action(
        db, action="upload_material", module="student_flow", target=material.label,
        detail={"node_id": str(node_id), "size": len(blob)}, student=student, request=request,
    )
    await db.commit()
    await db.refresh(material)
    return material


@router.get("/{node_id}/materials", response_model=list[MaterialOut], summary="环节材料列表")
async def node_materials(
    node_id: uuid.UUID,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(Material).where(
                Material.student_id == student.id, Material.node_id == node_id
            ).order_by(Material.created_at)
        )
    ).scalars().all()
    return list(rows)


@router.delete("/materials/{material_id}", response_model=Message, summary="删除材料")
async def delete_material(
    material_id: uuid.UUID,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    material = (
        await db.execute(
            select(Material).where(
                Material.id == material_id, Material.student_id == student.id
            )
        )
    ).scalar_one_or_none()
    if material is None:
        raise NotFoundError("材料不存在")
    if material.status == "approved":
        raise ValidationError("已通过审核的材料不能删除")
    path = resolve_upload_path(material.file_path)
    await db.delete(material)
    await db.commit()
    if path and path.exists():
        try:
            path.unlink()
        except OSError:
            pass
    return Message(message="材料已删除")
