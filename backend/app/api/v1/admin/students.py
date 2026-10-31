"""管理端—新生档案、报到进度与材料审核（按学校隔离）。"""

from __future__ import annotations

import asyncio
import io
import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.csv_export import csv_response
from app.core.deps import require_perms, scoped_department_id
from app.core.exceptions import ValidationError
from app.core.pagination import Page, PageParams
from app.core.security import encrypt_field, hash_password, mask_id_card
from app.core.tenant import TenantContext, get_tenant
from app.core.timeutil import to_local
from app.db.session import get_db
from app.models import (
    Department,
    DormBuilding,
    Major,
    Material,
    Student,
    StudentFlowProgress,
    User,
)
from app.schemas.common import Message
from app.schemas.student import (
    ImportResult,
    MaterialOut,
    NodeReviewRequest,
    ProgressOverview,
    ReviewRequest,
    StudentCreate,
    StudentOut,
    StudentStats,
    StudentUpdate,
)
from app.services.audit import log_action
from app.services.flow_service import build_progress, ensure_progress_rows
from app.services.import_service import (
    import_students,
    preview_students,
    undo_import_batch,
)
from app.services.lookups import load_department_names
from app.services.student_service import (
    get_student,
    review_material,
    review_node,
    student_to_out,
)

router = APIRouter(prefix="/students", tags=["管理端-新生管理"])


def _school_cond(tenant: TenantContext):
    return Student.school_id == tenant.school_id if tenant.school_id else None


def _base_filter(
    stmt, tenant: TenantContext, *, campus_id, department_id, dorm_id, checkin_status, q,
    dept_scope: uuid.UUID | None = None,
):
    cond = _school_cond(tenant)
    if cond is not None:
        stmt = stmt.where(cond)
    stmt = stmt.where(Student.deleted_at.is_(None))
    if campus_id:
        stmt = stmt.where(Student.campus_id == campus_id)
    # 院系级角色强制收口：忽略前端传入的 department_id，只认本人院系
    if dept_scope:
        stmt = stmt.where(Student.department_id == dept_scope)
    elif department_id:
        stmt = stmt.where(Student.department_id == department_id)
    if dorm_id:
        stmt = stmt.where(Student.dorm_building_id == dorm_id)
    if checkin_status:
        stmt = stmt.where(Student.checkin_status == checkin_status)
    if q:
        stmt = stmt.where(
            or_(Student.name.ilike(f"%{q}%"), Student.student_no.ilike(f"%{q}%"),
                Student.phone.ilike(f"%{q}%"), Student.class_name.ilike(f"%{q}%"))
        )
    return stmt


async def _load_student(
    db: AsyncSession, student_id: uuid.UUID, tenant: TenantContext, user: User
):
    """按租户 + 院系范围加载新生，越权等同于不存在（404）。"""
    return await get_student(
        db, student_id, tenant.school_id, scoped_department_id(user)
    )


@router.get("", response_model=Page[StudentOut], summary="新生列表")
async def list_students(
    campus_id: uuid.UUID | None = Query(None),
    department_id: uuid.UUID | None = Query(None),
    dorm_id: uuid.UUID | None = Query(None),
    checkin_status: str | None = Query(None),
    q: str | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    user: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    campus_id = tenant.require_campus(campus_id)
    stmt = _base_filter(
        select(Student), tenant, campus_id=campus_id, department_id=department_id,
        dorm_id=dorm_id, checkin_status=checkin_status, q=q,
        dept_scope=scoped_department_id(user),
    )
    total = int((await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one())
    rows = (
        await db.execute(
            stmt.order_by(Student.student_no).offset((page - 1) * size).limit(size)
        )
    ).scalars().all()
    return Page.build([student_to_out(s) for s in rows], total, PageParams(page=page, size=size))


@router.get("/stats", response_model=StudentStats, summary="报到统计")
async def student_stats(
    campus_id: uuid.UUID | None = Query(None),
    user: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
) -> StudentStats:
    campus_id = tenant.require_campus(campus_id)
    dept_scope = scoped_department_id(user)
    stmt = select(Student).where(
        Student.school_id == tenant.school_id, Student.deleted_at.is_(None)
    )
    if campus_id:
        stmt = stmt.where(Student.campus_id == campus_id)
    if dept_scope:
        stmt = stmt.where(Student.department_id == dept_scope)
    students = (await db.execute(stmt)).scalars().all()

    by_dept: dict[str, dict] = {}
    names = await load_department_names(db, (s.department_id for s in students))
    for s in students:
        key = names.get(s.department_id, "未分配") if s.department_id else "未分配"
        item = by_dept.setdefault(key, {"name": key, "total": 0, "checked_in": 0})
        item["total"] += 1
        if s.checkin_status == "checked_in":
            item["checked_in"] += 1

    pending_stmt = (
        select(func.count())
        .select_from(Material)
        .join(Student, Student.id == Material.student_id)
        .where(
            Material.status == "pending",
            Student.school_id == tenant.school_id,
            Student.deleted_at.is_(None),
        )
    )
    if campus_id:
        pending_stmt = pending_stmt.where(Student.campus_id == campus_id)
    if dept_scope:
        pending_stmt = pending_stmt.where(Student.department_id == dept_scope)
    pending = int((await db.execute(pending_stmt)).scalar_one())

    trend: dict[str, int] = {}
    for s in students:
        local = to_local(s.checkin_at)
        if local is None:
            continue
        day = local.strftime("%Y-%m-%d")
        trend[day] = trend.get(day, 0) + 1

    return StudentStats(
        total=len(students),
        checked_in=sum(1 for s in students if s.checkin_status == "checked_in"),
        in_progress=sum(1 for s in students if s.checkin_status == "in_progress"),
        not_started=sum(1 for s in students if s.checkin_status == "not_started"),
        pending_review=pending,
        by_department=sorted(by_dept.values(), key=lambda x: -x["total"]),
        trend=[{"date": k, "count": v} for k, v in sorted(trend.items())],
    )


@router.get("/import-template", summary="下载导入模板")
async def download_template(_: User = Depends(require_perms("student:read"))):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "新生名单"
    headers = ["学号", "姓名", "性别", "身份证号", "手机号", "院系", "专业", "班级", "宿舍楼", "房间号", "床位号", "生源地"]
    ws.append(headers)
    ws.append(["2026010199", "张三", "男", "320102200801010000", "13800000999",
               "计算机与人工智能学院", "计算机科学与技术", "计算机 2601 班", "启明苑 1 号楼", "301", "1", "江苏南京"])
    for i, width in enumerate([16, 12, 8, 22, 16, 24, 24, 18, 18, 10, 10, 14]):
        ws.column_dimensions[chr(65 + i)].width = width
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="student-import-template.xlsx"'},
    )


@router.post("/import/preview", response_model=ImportResult, summary="预检新生名单（不写库）")
async def preview_student_list(
    campus_id: uuid.UUID = Form(...),
    template_id: uuid.UUID | None = Form(None),
    file: UploadFile = File(...),
    _: User = Depends(require_perms("student:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    resolved_campus = tenant.require_campus(campus_id)
    if resolved_campus is None:
        raise ValidationError("请先配置校区")
    campus_id = resolved_campus
    name = file.filename or ""
    if not (name.lower().endswith(".xlsx") or name.lower().endswith(".csv")):
        raise ValidationError("仅支持 .xlsx 或 .csv 名单文件")
    blob = await file.read()
    if len(blob) > 20 * 1024 * 1024:
        raise ValidationError("文件不能超过 20MB")
    try:
        result = await preview_students(
            db, school_id=tenant.school_id, campus_id=campus_id, filename=name, blob=blob,
        )
    except RuntimeError as exc:
        raise ValidationError(str(exc)) from exc
    return ImportResult(**result)


@router.post("/import/error-report", summary="下载导入错误清单（CSV）")
async def download_import_errors(
    campus_id: uuid.UUID = Form(...),
    file: UploadFile = File(...),
    _: User = Depends(require_perms("student:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    resolved_campus = tenant.require_campus(campus_id)
    if resolved_campus is None:
        raise ValidationError("请先配置校区")
    campus_id = resolved_campus
    name = file.filename or ""
    if not (name.lower().endswith(".xlsx") or name.lower().endswith(".csv")):
        raise ValidationError("仅支持 .xlsx 或 .csv 名单文件")
    blob = await file.read()
    if len(blob) > 20 * 1024 * 1024:
        raise ValidationError("文件不能超过 20MB")
    try:
        result = await preview_students(
            db, school_id=tenant.school_id, campus_id=campus_id, filename=name, blob=blob,
            limit=0,
        )
    except RuntimeError as exc:
        raise ValidationError(str(exc)) from exc

    rows: list[list[object]] = [["行号", "学号", "问题"]]
    for item in result["errors"]:
        rows.append([item.get("row", ""), item.get("student_no", ""), item.get("message", "")])
    return csv_response(rows, "import-errors.csv")


@router.post("/import/{batch_id}/undo", summary="撤销本次导入新建的新生")
async def undo_student_import(
    batch_id: str,
    request: Request,
    user: User = Depends(require_perms("student:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    result = await undo_import_batch(db, school_id=tenant.school_id, batch_id=batch_id)
    await log_action(
        db, action="undo_import", module="student", target=batch_id,
        detail=result, user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    return result


@router.post("/import", response_model=ImportResult, summary="批量导入新生")
async def import_student_list(
    request: Request,
    campus_id: uuid.UUID = Form(...),
    template_id: uuid.UUID | None = Form(None),
    file: UploadFile = File(...),
    user: User = Depends(require_perms("student:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    resolved_campus = tenant.require_campus(campus_id)
    if resolved_campus is None:
        raise ValidationError("请先配置校区")
    campus_id = resolved_campus
    name = file.filename or ""
    if not (name.lower().endswith(".xlsx") or name.lower().endswith(".csv")):
        raise ValidationError("仅支持 .xlsx 或 .csv 名单文件")
    blob = await file.read()
    if len(blob) > 20 * 1024 * 1024:
        raise ValidationError("文件不能超过 20MB")
    batch_id = f"imp_{uuid.uuid4().hex[:12]}"
    try:
        result = await import_students(
            db, school_id=tenant.school_id, campus_id=campus_id, filename=name,
            blob=blob, template_id=template_id, batch_id=batch_id,
        )
    except RuntimeError as exc:
        raise ValidationError(str(exc)) from exc
    await log_action(
        db, action="import", module="student", target=name,
        detail={k: v for k, v in result.items() if k != "errors"}, user=user, request=request,
        school_id=tenant.school_id,
    )
    await db.commit()
    return ImportResult(**result)


@router.get("/export", summary="导出新生名单")
async def export_students(
    request: Request,
    campus_id: uuid.UUID | None = Query(None),
    user: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    from openpyxl import Workbook

    campus_id = tenant.require_campus(campus_id)
    stmt = select(Student).where(
        Student.school_id == tenant.school_id, Student.deleted_at.is_(None)
    )
    if campus_id:
        stmt = stmt.where(Student.campus_id == campus_id)
    dept_scope = scoped_department_id(user)
    if dept_scope:
        stmt = stmt.where(Student.department_id == dept_scope)
    students = (await db.execute(stmt.order_by(Student.student_no))).scalars().all()

    wb = Workbook()
    ws = wb.active
    ws.title = "新生报到情况"
    ws.append(["学号", "姓名", "性别", "院系", "专业", "班级", "宿舍", "房间", "床位",
               "手机号", "身份证号", "报到状态", "完成度", "报到时间"])
    for s in students:
        ws.append([
            s.student_no, s.name, s.gender,
            s.department.name if s.department else "", s.major.name if s.major else "",
            s.class_name, s.dorm.name if s.dorm else "", s.room_no, s.bed_no,
            s.phone, s.id_card_mask, s.checkin_status, s.progress_percent,
            s.checkin_at.strftime("%Y-%m-%d %H:%M") if s.checkin_at else "",
        ])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    await log_action(
        db, action="export", module="student", target="新生名单",
        detail={
            "count": len(students),
            "campus_id": str(campus_id or ""),
            "department_id": str(dept_scope or ""),
        },
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="students.xlsx"'},
    )


@router.post("", response_model=StudentOut, status_code=201, summary="新增新生")
async def create_student(
    payload: StudentCreate,
    request: Request,
    user: User = Depends(require_perms("student:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    campus_id = tenant.require_campus(payload.campus_id)
    if campus_id is None:
        raise ValidationError("请先配置校区")
    exists = (
        await db.execute(
            select(Student).where(
                Student.school_id == tenant.school_id,
                Student.student_no == payload.student_no,
            )
        )
    ).scalar_one_or_none()
    if exists:
        if exists.deleted_at is not None:
            raise ValidationError("该学号存在于回收站，请先恢复或彻底删除后再新增")
        raise ValidationError("学号已存在")
    data = payload.model_dump(exclude={"id_card"})
    data["campus_id"] = campus_id
    # 院系管理员只能在本院系下建号
    dept_scope = scoped_department_id(user)
    if dept_scope:
        data["department_id"] = dept_scope
    if tenant.school_id is None:
        raise ValidationError("请先选择要管理的学校")
    await _validate_student_refs(
        db,
        tenant.school_id,
        department_id=data.get("department_id"),
        major_id=data.get("major_id"),
        dorm_building_id=data.get("dorm_building_id"),
    )
    student = Student(
        **data,
        school_id=tenant.school_id,
        id_card_encrypted=encrypt_field(payload.id_card) if payload.id_card else "",
        id_card_mask=mask_id_card(payload.id_card) if payload.id_card else "",
        password_hash=await asyncio.to_thread(
            hash_password, payload.student_no[-6:] + "Qm"
        ),
        must_change_password=True,
    )
    db.add(student)
    await db.flush()
    await ensure_progress_rows(db, student)
    await log_action(
        db, action="create", module="student", target=student.student_no,
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    student = await get_student(db, student.id, tenant.school_id)
    return student_to_out(student)


async def _validate_student_refs(
    db: AsyncSession,
    school_id: uuid.UUID,
    *,
    department_id: uuid.UUID | None,
    major_id: uuid.UUID | None,
    dorm_building_id: uuid.UUID | None,
) -> None:
    """院系/专业/宿舍楼必须属于本校，避免跨租户外键注入。"""
    if department_id is not None:
        row = (
            await db.execute(
                select(Department.id).where(
                    Department.id == department_id, Department.school_id == school_id
                )
            )
        ).first()
        if row is None:
            raise ValidationError("院系不属于当前学校")
    if major_id is not None:
        row = (
            await db.execute(
                select(Major.id)
                .join(Department, Department.id == Major.department_id)
                .where(Major.id == major_id, Department.school_id == school_id)
            )
        ).first()
        if row is None:
            raise ValidationError("专业不属于当前学校")
    if dorm_building_id is not None:
        row = (
            await db.execute(
                select(DormBuilding.id).where(
                    DormBuilding.id == dorm_building_id,
                    DormBuilding.school_id == school_id,
                )
            )
        ).first()
        if row is None:
            raise ValidationError("宿舍楼不属于当前学校")


@router.get("/{student_id}", response_model=StudentOut, summary="新生详情")
async def read_student(
    student_id: uuid.UUID,
    user: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    student = await _load_student(db, student_id, tenant, user)
    return student_to_out(student)


@router.put("/{student_id}", response_model=StudentOut, summary="更新新生信息")
async def update_student(
    student_id: uuid.UUID,
    payload: StudentUpdate,
    request: Request,
    user: User = Depends(require_perms("student:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    student = await _load_student(db, student_id, tenant, user)
    updates = payload.model_dump(exclude_unset=True)
    if tenant.school_id is None:
        raise ValidationError("请先选择要管理的学校")
    await _validate_student_refs(
        db,
        tenant.school_id,
        department_id=updates.get("department_id", student.department_id),
        major_id=updates.get("major_id", student.major_id),
        dorm_building_id=updates.get("dorm_building_id", student.dorm_building_id),
    )
    for k, v in updates.items():
        setattr(student, k, v)
    await log_action(
        db, action="update", module="student", target=student.student_no,
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    student = await _load_student(db, student_id, tenant, user)
    return student_to_out(student)


@router.post("/{student_id}/reset-activation", response_model=Message, summary="重置为待激活")
async def reset_student_activation(
    student_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_perms("student:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    """把账号退回「名单已导入、未激活」，学生需重新用身份证后 6 位激活。

    密码同时恢复成初始密码（学号后 6 位 + Qm）：令牌里的 pv 会失配，
    学生当前的登录会话会被立即踢下线。
    """
    tenant.ensure_writable()
    student = await _load_student(db, student_id, tenant, user)
    if student.activated_at is None:
        raise ValidationError("该账号本来就是待激活状态")
    student.activated_at = None
    student.password_hash = await asyncio.to_thread(
        hash_password, student.student_no[-6:] + "Qm"
    )
    student.must_change_password = True
    await log_action(
        db, action="reset_activation", module="student", target=student.student_no,
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    return Message(message=f"{student.name} 已重置为待激活，请通知学生重新激活账号")


@router.delete("/{student_id}", response_model=Message, summary="删除新生")
async def delete_student(
    student_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_perms("student:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    student = await _load_student(db, student_id, tenant, user)
    from datetime import UTC, datetime

    student.deleted_at = datetime.now(UTC)
    student.is_active = False
    await log_action(
        db, action="soft_delete", module="student", target=student.student_no,
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    return Message(message="已删除")


@router.get("/{student_id}/progress", response_model=ProgressOverview, summary="新生报到进度")
async def student_progress(
    student_id: uuid.UUID,
    user: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    student = await _load_student(db, student_id, tenant, user)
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
    return overview


@router.get("/{student_id}/materials", response_model=list[MaterialOut], summary="新生材料列表")
async def student_materials(
    student_id: uuid.UUID,
    user: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    await _load_student(db, student_id, tenant, user)
    rows = (
        await db.execute(
            select(Material).where(Material.student_id == student_id).order_by(Material.created_at)
        )
    ).scalars().all()
    return list(rows)


@router.post("/materials/{material_id}/review", response_model=MaterialOut, summary="审核材料")
async def review_material_api(
    material_id: uuid.UUID,
    payload: ReviewRequest,
    request: Request,
    user: User = Depends(require_perms("student:review")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    material = await review_material(
        db, material_id=material_id, status=payload.status,
        comment=payload.comment, reviewer=user, request=request,
        school_id=tenant.school_id, department_id=scoped_department_id(user),
    )
    await db.commit()
    await db.refresh(material)
    return material


@router.post("/{student_id}/nodes/{node_id}/review", response_model=ProgressOverview, summary="核验环节")
async def review_node_api(
    student_id: uuid.UUID,
    node_id: uuid.UUID,
    payload: NodeReviewRequest,
    request: Request,
    user: User = Depends(require_perms("student:review")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    student = await _load_student(db, student_id, tenant, user)
    await review_node(
        db, student=student, node_id=node_id, status=payload.status,
        reason=payload.reason, reviewer=user, request=request,
    )
    await db.commit()
    student = await _load_student(db, student_id, tenant, user)
    return await build_progress(db, student)


@router.get("/pending/reviews", summary="待审核材料与环节")
async def pending_reviews(
    campus_id: uuid.UUID | None = Query(None),
    user: User = Depends(require_perms("student:review")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    campus_id = tenant.require_campus(campus_id)
    dept_scope = scoped_department_id(user)
    stmt = (
        select(Material)
        .join(Student, Student.id == Material.student_id)
        .where(
            Material.status == "pending",
            Student.school_id == tenant.school_id,
            Student.deleted_at.is_(None),
        )
    )
    if campus_id:
        stmt = stmt.where(Student.campus_id == campus_id)
    if dept_scope:
        stmt = stmt.where(Student.department_id == dept_scope)
    materials = (await db.execute(stmt.limit(50))).scalars().all()
    student_ids = {m.student_id for m in materials}

    node_stmt = (
        select(StudentFlowProgress)
        .join(Student, Student.id == StudentFlowProgress.student_id)
        .where(
            StudentFlowProgress.status == "submitted",
            Student.school_id == tenant.school_id,
            Student.deleted_at.is_(None),
        )
    )
    if campus_id:
        node_stmt = node_stmt.where(Student.campus_id == campus_id)
    if dept_scope:
        node_stmt = node_stmt.where(Student.department_id == dept_scope)
    nodes = (await db.execute(node_stmt.limit(50))).scalars().all()

    extra_ids = {n.student_id for n in nodes} - student_ids
    all_ids = student_ids | extra_ids
    names: dict[uuid.UUID, tuple[str, str]] = {}
    if all_ids:
        rows = (
            await db.execute(select(Student).where(Student.id.in_(all_ids)))
        ).scalars().all()
        names = {s.id: (s.name, s.student_no) for s in rows}

    node_names: dict[uuid.UUID, str] = {}
    if nodes:
        from app.models import FlowNode

        node_rows = (
            await db.execute(
                select(FlowNode).where(FlowNode.id.in_({n.node_id for n in nodes}))
            )
        ).scalars().all()
        node_names = {n.id: n.name for n in node_rows}

    return {
        "materials": [
            {
                **MaterialOut.model_validate(m).model_dump(),
                "student_name": names.get(m.student_id, ("", ""))[0],
                "student_no": names.get(m.student_id, ("", ""))[1],
            }
            for m in materials
        ],
        "nodes": [
            {
                "id": str(n.id), "student_id": str(n.student_id),
                "node_id": str(n.node_id), "submitted_at": n.submitted_at,
                "student_name": names.get(n.student_id, ("", ""))[0],
                "student_no": names.get(n.student_id, ("", ""))[1],
                "node_name": node_names.get(n.node_id, "环节核验"),
            }
            for n in nodes
        ],
    }
