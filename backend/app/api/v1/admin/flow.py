"""管理端—迎新流程模板编排。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_perms
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.pagination import Page, PageParams
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import FlowTemplate, Student, StudentFlowProgress, User
from app.schemas.common import Message
from app.schemas.flow import (
    FlowNodeIn,
    FlowTemplateCreate,
    FlowTemplateDetail,
    FlowTemplateOut,
    FlowTemplateUpdate,
    FlowValidationResult,
)
from app.services.audit import log_action
from app.services.flow_service import replace_nodes, validate_nodes

router = APIRouter(prefix="/flow", tags=["管理端-流程配置"])


async def _load(db: AsyncSession, tenant: TenantContext, template_id: uuid.UUID) -> FlowTemplate:
    stmt = select(FlowTemplate).where(FlowTemplate.id == template_id)
    if tenant.school_id is not None:
        stmt = stmt.where(FlowTemplate.school_id == tenant.school_id)
    tpl = (await db.execute(stmt)).scalar_one_or_none()
    if tpl is None:
        raise NotFoundError("流程模板不存在")
    return tpl


def _deps_map(tpl: FlowTemplate) -> dict[str, list[str]]:
    code_by_id = {n.id: n.code for n in tpl.nodes}
    return {
        n.code: [code_by_id.get(d.depends_on_node_id, "") for d in n.dependencies if d.depends_on_node_id in code_by_id]
        for n in tpl.nodes
    }


def _to_detail(tpl: FlowTemplate, student_count: int = 0) -> FlowTemplateDetail:
    deps = _deps_map(tpl)
    nodes = []
    for n in sorted(tpl.nodes, key=lambda x: x.order_no):
        item = FlowNodeIn(
            code=n.code, name=n.name, order_no=n.order_no, node_type=n.node_type,  # type: ignore[arg-type]
            description=n.description, icon=n.icon, is_required=n.is_required,
            form_fields=n.form_fields or [], required_materials=n.required_materials or [],
            need_verify=n.need_verify, verifier_role=n.verifier_role,
            checkin_point_id=n.checkin_point_id, estimated_minutes=n.estimated_minutes,
            config=n.config or {}, depends_on=deps.get(n.code, []),
        ).model_dump()
        item["id"] = n.id
        nodes.append(item)
    detail = FlowTemplateDetail.model_validate(
        {
            **{c: getattr(tpl, c) for c in (
                "id", "campus_id", "name", "code", "version", "status", "description",
                "audience", "is_active", "published_at", "created_at", "updated_at",
            )},
            "node_count": len(tpl.nodes),
            "student_count": student_count,
            "nodes": nodes,
        }
    )
    return detail


@router.get("/templates", response_model=Page[FlowTemplateOut], summary="流程模板列表")
async def list_templates(
    campus_id: uuid.UUID | None = Query(None),
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    _: User = Depends(require_perms("flow:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(FlowTemplate).where(FlowTemplate.school_id == tenant.school_id)
    campus_id = tenant.require_campus(campus_id)
    if campus_id:
        stmt = stmt.where(FlowTemplate.campus_id == campus_id)
    if status:
        stmt = stmt.where(FlowTemplate.status == status)
    total = int(
        (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    )
    rows = (
        await db.execute(
            stmt.order_by(FlowTemplate.updated_at.desc()).offset((page - 1) * size).limit(size)
        )
    ).scalars().all()
    items = [
        FlowTemplateOut.model_validate(
            {
                **{c: getattr(t, c) for c in (
                    "id", "campus_id", "name", "code", "version", "status", "description",
                    "audience", "is_active", "published_at", "created_at", "updated_at",
                )},
                "node_count": len(t.nodes),
            }
        )
        for t in rows
    ]
    return Page.build(items, total, PageParams(page=page, size=size))


@router.get("/templates/{template_id}", response_model=FlowTemplateDetail, summary="模板详情（含节点）")
async def template_detail(
    template_id: uuid.UUID,
    _: User = Depends(require_perms("flow:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tpl = await _load(db, tenant, template_id)
    count = int(
        (
            await db.execute(
                select(func.count()).select_from(Student).where(Student.template_id == tpl.id)
            )
        ).scalar_one()
    )
    return _to_detail(tpl, count)


@router.post("/templates", response_model=FlowTemplateDetail, status_code=201, summary="新建流程模板")
async def create_template(
    payload: FlowTemplateCreate,
    request: Request,
    user: User = Depends(require_perms("flow:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    if payload.nodes:
        result = validate_nodes(payload.nodes)
        if not result.valid:
            raise ValidationError("流程配置校验未通过", detail=[e.model_dump() for e in result.errors])
    campus_id = tenant.require_campus(payload.campus_id)
    if campus_id is None:
        raise ValidationError("请先配置校区")
    exists = (
        await db.execute(
            select(FlowTemplate).where(
                FlowTemplate.school_id == tenant.school_id,
                FlowTemplate.campus_id == campus_id,
                FlowTemplate.code == payload.code,
            )
        )
    ).scalars().first()
    version = 1
    if exists:
        max_version = (
            await db.execute(
                select(func.max(FlowTemplate.version)).where(
                    FlowTemplate.school_id == tenant.school_id,
                    FlowTemplate.campus_id == campus_id,
                    FlowTemplate.code == payload.code,
                )
            )
        ).scalar_one()
        version = int(max_version or 1) + 1
        if exists.status == "published":
            raise ConflictError("该编码已存在已发布的流程，请使用「复制为新版本」")

    tpl = FlowTemplate(
        school_id=tenant.school_id, campus_id=campus_id, name=payload.name, code=payload.code,
        version=version, description=payload.description, audience=payload.audience,
        status="draft", created_by=user.id,
    )
    db.add(tpl)
    await db.flush()
    if payload.nodes:
        await replace_nodes(db, tpl, payload.nodes)
    await log_action(
        db, action="create", module="flow", target=tpl.name,
        detail={"code": tpl.code, "version": version, "nodes": len(payload.nodes)},
        user=user, request=request,
    )
    await db.commit()
    tpl = await _load(db, tenant, tpl.id)
    return _to_detail(tpl)


@router.put("/templates/{template_id}", response_model=FlowTemplateDetail, summary="更新模板与节点")
async def update_template(
    template_id: uuid.UUID,
    payload: FlowTemplateUpdate,
    request: Request,
    user: User = Depends(require_perms("flow:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    tpl = await _load(db, tenant, template_id)
    data = payload.model_dump(exclude_unset=True, exclude={"nodes"})
    # 已发布/启用中/已被新生绑定的模板不能原地改节点：replace_nodes 会删除旧节点，
    # 触发 student_flow_progress / appointments 的 ON DELETE CASCADE，造成静默丢数据。
    if payload.nodes is not None:
        used = int(
            (
                await db.execute(
                    select(func.count()).select_from(Student).where(Student.template_id == tpl.id)
                )
            ).scalar_one()
        )
        if tpl.is_active or tpl.status == "published" or used:
            raise ConflictError("该流程已发布或已被新生使用，不能直接修改节点；请先复制为新版本再编辑")
    for k, v in data.items():
        setattr(tpl, k, v)
    if payload.nodes is not None:
        nodes: list[FlowNodeIn] = payload.nodes
        await replace_nodes(db, tpl, nodes)
        # 未发布且无学生的草稿才允许原地编辑，保持草稿状态
        tpl.status = "draft"
    await log_action(
        db, action="update", module="flow", target=tpl.name,
        detail={"fields": list(data.keys()), "nodes": None if payload.nodes is None else len(payload.nodes)},
        user=user, request=request,
    )
    await db.commit()
    tpl = await _load(db, tenant, tpl.id)
    return _to_detail(tpl)


@router.post("/templates/{template_id}/validate", response_model=FlowValidationResult, summary="校验节点依赖")
async def validate_template(
    template_id: uuid.UUID,
    _: User = Depends(require_perms("flow:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tpl = await _load(db, tenant, template_id)
    deps = _deps_map(tpl)
    nodes = [
        FlowNodeIn(
            code=n.code, name=n.name, order_no=n.order_no, node_type=n.node_type,  # type: ignore[arg-type]
            depends_on=deps.get(n.code, []),
        )
        for n in tpl.nodes
    ]
    return validate_nodes(nodes)


@router.post("/templates/{template_id}/publish", response_model=Message, summary="发布模板")
async def publish_template(
    template_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_perms("flow:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    tpl = await _load(db, tenant, template_id)
    if not tpl.nodes:
        raise ValidationError("流程至少需要一个节点才能发布")
    deps = _deps_map(tpl)
    result = validate_nodes([
        FlowNodeIn(
            code=n.code, name=n.name, order_no=n.order_no, node_type=n.node_type,  # type: ignore[arg-type]
            depends_on=deps.get(n.code, []),
        )
        for n in tpl.nodes
    ])
    if not result.valid:
        raise ValidationError("流程配置校验未通过", detail=[e.model_dump() for e in result.errors])
    tpl.status = "published"
    tpl.published_at = datetime.now(UTC)
    await log_action(db, action="publish", module="flow", target=tpl.name, user=user, request=request)
    await db.commit()
    return Message(message="流程已发布")


@router.post("/templates/{template_id}/activate", response_model=Message, summary="启用模板（同校区唯一生效）")
async def activate_template(
    template_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_perms("flow:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    tpl = await _load(db, tenant, template_id)
    if not tpl.nodes:
        raise ValidationError("流程为空，无法启用")
    deps = _deps_map(tpl)
    result = validate_nodes([
        FlowNodeIn(
            code=n.code, name=n.name, order_no=n.order_no, node_type=n.node_type,  # type: ignore[arg-type]
            depends_on=deps.get(n.code, []),
        )
        for n in tpl.nodes
    ])
    if not result.valid:
        raise ValidationError("流程配置校验未通过", detail=[e.model_dump() for e in result.errors])
    others = (
        await db.execute(
            select(FlowTemplate).where(
                FlowTemplate.school_id == tenant.school_id,
                FlowTemplate.campus_id == tpl.campus_id,
                FlowTemplate.id != tpl.id,
            )
        )
    ).scalars().all()
    for other in others:
        other.is_active = False
        if other.status == "published":
            other.status = "archived"
    tpl.is_active = True
    tpl.status = "published"
    tpl.published_at = tpl.published_at or datetime.now(UTC)

    # 为该校区尚未绑定模板的新生分配本流程
    students = (
        await db.execute(
            select(Student).where(
                Student.school_id == tenant.school_id,
                Student.campus_id == tpl.campus_id,
                Student.template_id.is_(None),
            )
        )
    ).scalars().all()
    for stu in students:
        stu.template_id = tpl.id
        existing = {
            p.node_id
            for p in (
                await db.execute(
                    select(StudentFlowProgress).where(StudentFlowProgress.student_id == stu.id)
                )
            ).scalars().all()
        }
        for node in tpl.nodes:
            if node.id not in existing:
                db.add(
                    StudentFlowProgress(
                        student_id=stu.id, template_id=tpl.id, node_id=node.id, status="pending"
                    )
                )
    await log_action(
        db, action="activate", module="flow", target=tpl.name,
        detail={"assigned_students": len(students)}, user=user, request=request,
    )
    await db.commit()
    return Message(message=f"流程已启用，已为 {len(students)} 名新生生成报到任务")


@router.post("/templates/{template_id}/duplicate", response_model=FlowTemplateDetail, summary="复制为新版本")
async def duplicate_template(
    template_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_perms("flow:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    src = await _load(db, tenant, template_id)
    deps = _deps_map(src)
    max_version = (
        await db.execute(
            select(func.max(FlowTemplate.version)).where(
                FlowTemplate.school_id == tenant.school_id,
                FlowTemplate.campus_id == src.campus_id,
                FlowTemplate.code == src.code,
            )
        )
    ).scalar_one()
    tpl = FlowTemplate(
        school_id=tenant.school_id, campus_id=src.campus_id, name=src.name, code=src.code,
        version=int(max_version or 1) + 1, description=src.description,
        audience=src.audience, status="draft", created_by=user.id,
    )
    db.add(tpl)
    await db.flush()
    nodes = [
        FlowNodeIn(
            code=n.code, name=n.name, order_no=n.order_no, node_type=n.node_type,  # type: ignore[arg-type]
            description=n.description, icon=n.icon, is_required=n.is_required,
            form_fields=n.form_fields or [], required_materials=n.required_materials or [],
            need_verify=n.need_verify, verifier_role=n.verifier_role,
            checkin_point_id=n.checkin_point_id, estimated_minutes=n.estimated_minutes,
            config=n.config or {}, depends_on=deps.get(n.code, []),
        )
        for n in src.nodes
    ]
    await replace_nodes(db, tpl, nodes)
    await log_action(
        db, action="duplicate", module="flow", target=tpl.name,
        detail={"version": tpl.version}, user=user, request=request,
    )
    await db.commit()
    tpl = await _load(db, tenant, tpl.id)
    return _to_detail(tpl)


@router.delete("/templates/{template_id}", response_model=Message, summary="删除模板")
async def delete_template(
    template_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_perms("flow:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    tpl = await _load(db, tenant, template_id)
    if tpl.is_active:
        raise ConflictError("启用中的流程不能删除，请先启用其他流程")
    used = int(
        (
            await db.execute(
                select(func.count()).select_from(Student).where(Student.template_id == tpl.id)
            )
        ).scalar_one()
    )
    if used:
        raise ConflictError(f"该流程已被 {used} 名新生使用，不能删除")
    await db.delete(tpl)
    await log_action(db, action="delete", module="flow", target=tpl.name, user=user, request=request)
    await db.commit()
    return Message(message="流程已删除")
