"""管理端—新生档案、报到进度与材料审核。"""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_perms
from app.core.exceptions import ValidationError
from app.core.pagination import Page, PageParams
from app.core.security import encrypt_field, hash_password, mask_id_card
from app.db.session import get_db
from app.models import (
    Department, DormBuilding, Material, Student, StudentFlowProgress, User,
)
from app.schemas.common import Message
from app.schemas.student import (
    ImportResult, MaterialOut, NodeReviewRequest, ProgressOverview, ReviewRequest,
    StudentCreate, StudentOut, StudentStats, StudentUpdate,
)
from app.services.audit import log_action
from app.services.flow_service import build_progress, ensure_progress_rows
from app.services.import_service import import_students
from app.services.student_service import (
    get_student, review_material, review_node, student_to_out,
)

router = APIRouter(prefix="/students", tags=["管理端-新生管理"])


def _base_filter(stmt, *, campus_id, department_id, dorm_id, checkin_status, q):
    if campus_id:
        stmt = stmt.where(Student.campus_id == campus_id)
    if department_id:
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


@router.get("", response_model=Page[StudentOut], summary="新生列表")
async def list_students(
    campus_id: uuid.UUID | None = Query(None),
    department_id: uuid.UUID | None = Query(None),
    dorm_id: uuid.UUID | None = Query(None),
    checkin_status: str | None = Query(None),
    q: str | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    _: User = Depends(require_perms("student:read")),
    db: AsyncSession = Depends(get_db),
):
    stmt = _base_filter(
        select(Student), campus_id=campus_id, department_id=department_id,
        dorm_id=dorm_id, checkin_status=checkin_status, q=q,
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
    _: User = Depends(require_perms("student:read")),
    db: AsyncSession = Depends(get_db),
) -> StudentStats:
    stmt = select(Student)
    if campus_id:
        stmt = stmt.where(Student.campus_id == campus_id)
    students = (await db.execute(stmt)).scalars().all()

    by_dept: dict[str, dict] = {}
    dept_ids = [s.department_id for s in students if s.department_id]
    names: dict[uuid.UUID, str] = {}
    if dept_ids:
        rows = (
            await db.execute(select(Department).where(Department.id.in_(dept_ids)))
        ).scalars().all()
        names = {d.id: d.name for d in rows}
    for s in students:
        key = names.get(s.department_id, "未分配") if s.department_id else "未分配"
        item = by_dept.setdefault(key, {"name": key, "total": 0, "checked_in": 0})
        item["total"] += 1
        if s.checkin_status == "checked_in":
            item["checked_in"] += 1

    pending = int(
        (
            await db.execute(
                select(func.count()).select_from(Material).where(Material.status == "pending")
            )
        ).scalar_one()
    )
    trend: dict[str, int] = {}
    for s in students:
        if s.checkin_at:
            day = s.checkin_at.strftime("%Y-%m-%d")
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


@router.post("/import", response_model=ImportResult, summary="批量导入新生")
async def import_student_list(
    request: Request,
    campus_id: uuid.UUID = Form(...),
    template_id: uuid.UUID | None = Form(None),
    file: UploadFile = File(...),
    user: User = Depends(require_perms("student:write")),
    db: AsyncSession = Depends(get_db),
):
    name = file.filename or ""
    if not (name.lower().endswith(".xlsx") or name.lower().endswith(".csv")):
        raise ValidationError("仅支持 .xlsx 或 .csv 名单文件")
    blob = await file.read()
    if len(blob) > 20 * 1024 * 1024:
        raise ValidationError("文件不能超过 20MB")
    try:
        result = await import_students(
            db, campus_id=campus_id, filename=name, blob=blob, template_id=template_id
        )
    except RuntimeError as exc:
        raise ValidationError(str(exc)) from exc
    await log_action(
        db, action="import", module="student", target=name,
        detail={k: v for k, v in result.items() if k != "errors"}, user=user, request=request,
    )
    await db.commit()
    return ImportResult(**result)


@router.get("/export", summary="导出新生名单")
async def export_students(
    campus_id: uuid.UUID | None = Query(None),
    _: User = Depends(require_perms("student:read")),
    db: AsyncSession = Depends(get_db),
):
    from openpyxl import Workbook

    stmt = select(Student)
    if campus_id:
        stmt = stmt.where(Student.campus_id == campus_id)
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
    db: AsyncSession = Depends(get_db),
):
    exists = (
        await db.execute(select(Student).where(Student.student_no == payload.student_no))
    ).scalar_one_or_none()
    if exists:
        raise ValidationError("学号已存在")
    data = payload.model_dump(exclude={"id_card"})
    student = Student(
        **data,
        id_card_encrypted=encrypt_field(payload.id_card) if payload.id_card else "",
        id_card_mask=mask_id_card(payload.id_card) if payload.id_card else "",
        password_hash=hash_password(payload.student_no[-6:] + "Qm"),
        must_change_password=True,
    )
    db.add(student)
    await db.flush()
    await ensure_progress_rows(db, student)
    await log_action(db, action="create", module="student", target=student.student_no, user=user, request=request)
    await db.commit()
    student = await get_student(db, student.id)
    return student_to_out(student)


@router.get("/{student_id}", response_model=StudentOut, summary="新生详情")
async def read_student(
    student_id: uuid.UUID,
    _: User = Depends(require_perms("student:read")),
    db: AsyncSession = Depends(get_db),
):
    student = await get_student(db, student_id)
    await ensure_progress_rows(db, student)
    await build_progress(db, student)
    await db.commit()
    student = await get_student(db, student_id)
    return student_to_out(student)


@router.put("/{student_id}", response_model=StudentOut, summary="更新新生信息")
async def update_student(
    student_id: uuid.UUID,
    payload: StudentUpdate,
    request: Request,
    user: User = Depends(require_perms("student:write")),
    db: AsyncSession = Depends(get_db),
):
    student = await get_student(db, student_id)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(student, k, v)
    await log_action(db, action="update", module="student", target=student.student_no, user=user, request=request)
    await db.commit()
    student = await get_student(db, student_id)
    return student_to_out(student)


@router.delete("/{student_id}", response_model=Message, summary="删除新生")
async def delete_student(
    student_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_perms("student:write")),
    db: AsyncSession = Depends(get_db),
):
    student = await get_student(db, student_id)
    await db.delete(student)
    await log_action(db, action="delete", module="student", target=student.student_no, user=user, request=request)
    await db.commit()
    return Message(message="已删除")


@router.get("/{student_id}/progress", response_model=ProgressOverview, summary="新生报到进度")
async def student_progress(
    student_id: uuid.UUID,
    _: User = Depends(require_perms("student:read")),
    db: AsyncSession = Depends(get_db),
):
    student = await get_student(db, student_id)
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
    await db.commit()
    return overview


@router.get("/{student_id}/materials", response_model=list[MaterialOut], summary="新生材料列表")
async def student_materials(
    student_id: uuid.UUID,
    _: User = Depends(require_perms("student:read")),
    db: AsyncSession = Depends(get_db),
):
    await get_student(db, student_id)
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
    db: AsyncSession = Depends(get_db),
):
    material = await review_material(
        db, material_id=material_id, status=payload.status,
        comment=payload.comment, reviewer=user, request=request,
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
    db: AsyncSession = Depends(get_db),
):
    student = await get_student(db, student_id)
    await review_node(
        db, student=student, node_id=node_id, status=payload.status,
        reason=payload.reason, reviewer=user, request=request,
    )
    await db.commit()
    student = await get_student(db, student_id)
    return await build_progress(db, student)


@router.get("/pending/reviews", summary="待审核材料与环节")
async def pending_reviews(
    campus_id: uuid.UUID | None = Query(None),
    _: User = Depends(require_perms("student:review")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Material).where(Material.status == "pending")
    if campus_id:
        stmt = stmt.join(Student, Student.id == Material.student_id).where(Student.campus_id == campus_id)
    materials = (await db.execute(stmt.limit(50))).scalars().all()
    student_ids = {m.student_id for m in materials}
    names: dict[uuid.UUID, tuple[str, str]] = {}
    if student_ids:
        rows = (
            await db.execute(select(Student).where(Student.id.in_(student_ids)))
        ).scalars().all()
        names = {s.id: (s.name, s.student_no) for s in rows}

    node_stmt = select(StudentFlowProgress).where(StudentFlowProgress.status == "submitted")
    nodes = (await db.execute(node_stmt.limit(50))).scalars().all()

    node_names: dict[uuid.UUID, str] = {}
    if nodes:
        from app.models import FlowNode

        node_rows = (
            await db.execute(
                select(FlowNode).where(FlowNode.id.in_({n.node_id for n in nodes}))
            )
        ).scalars().all()
        node_names = {n.id: n.name for n in node_rows}

    extra_ids = {n.student_id for n in nodes} - student_ids
    if extra_ids:
        rows = (
            await db.execute(select(Student).where(Student.id.in_(extra_ids)))
        ).scalars().all()
        for s in rows:
            names[s.id] = (s.name, s.student_no)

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
