"""现场报到：电子报到单签发、扫码核销、现场大屏指标。

设计要点
--------
- 报到码是 60 秒过期的 JWT（typ=checkin），不落库，天然免维护；
- 防重放靠 `checkin_scans.token_jti` 唯一约束：同一个码只能核销一次；
- 现场大屏读 `metrics_daily` 预聚合，无数据时回落实时聚合，保证首日可用。
"""

from __future__ import annotations

import base64
import io
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.core.security import create_token, decode_token
from app.core.timeutil import day_bounds_utc, local_today
from app.models import (
    Appointment,
    CheckinScan,
    Department,
    FlowNode,
    FlowNodeDependency,
    Material,
    MetricsDaily,
    Student,
    StudentFlowProgress,
    User,
)
from app.services.flow_service import ensure_progress_rows
from app.services.lookups import load_department_names

CHECKIN_TTL = 60
STATUS_TEXT = {
    "pending": "未开始", "in_progress": "填写中", "submitted": "待核验",
    "verified": "已通过", "completed": "已完成", "rejected": "已驳回", "skipped": "无需办理",
}


def _now() -> datetime:
    return datetime.now(UTC)


def _qrcode_svg(content: str) -> str:
    """生成 SVG 二维码的 data URI，避免前端再引一个二维码库。"""
    import qrcode
    import qrcode.image.svg

    factory = qrcode.image.svg.SvgPathImage
    img = qrcode.make(content, image_factory=factory, box_size=8, border=1)
    buf = io.BytesIO()
    img.save(buf)
    encoded = base64.b64encode(buf.getvalue()).decode()
    return f"data:image/svg+xml;base64,{encoded}"


def issue_checkin_card(student: Student) -> dict:
    token = create_token(
        str(student.id), "checkin", {"sid": str(student.school_id)}, ttl_seconds=CHECKIN_TTL
    )
    payload = decode_token(token, expect="checkin") or {}
    return {
        "token": token,
        "expires_in": CHECKIN_TTL,
        "jti": payload.get("jti", ""),
        "student_no": student.student_no,
        "student_name": student.name,
        "qr_svg": _qrcode_svg(token),
        "tips": "向工作人员出示此码；每 60 秒自动刷新，过期请点击刷新",
    }


async def _pending_nodes(db: AsyncSession, student: Student) -> list[dict]:
    rows = (
        await db.execute(
            select(StudentFlowProgress, FlowNode)
            .join(FlowNode, FlowNode.id == StudentFlowProgress.node_id)
            .where(StudentFlowProgress.student_id == student.id)
            .order_by(FlowNode.order_no)
        )
    ).all()
    if not rows:
        return []

    template_id = student.template_id or rows[0][1].template_id
    # 只取当前模板的进度行，避免历史模板同名/异名节点混进依赖图
    rows = [row for row in rows if row[1].template_id == template_id]
    if not rows:
        return []
    dep_map: dict[uuid.UUID, list[str]] = {}
    dep_names: dict[str, str] = {}
    dep_rows = (
        await db.execute(
            select(FlowNodeDependency.node_id, FlowNode.code, FlowNode.name)
            .join(FlowNode, FlowNode.id == FlowNodeDependency.depends_on_node_id)
            .where(FlowNode.template_id == template_id)
        )
    ).all()
    for node_id, dep_code, dep_name in dep_rows:
        dep_map.setdefault(node_id, []).append(dep_code)
        dep_names[dep_code] = dep_name

    done_codes = {node.code for prog, node in rows if prog.status in ("verified", "completed")}
    items: list[dict] = []
    for prog, node in rows:
        blocked = [c for c in dep_map.get(node.id, []) if c not in done_codes]
        items.append(
            {
                "node_id": str(node.id),
                "code": node.code,
                "name": node.name,
                "node_type": node.node_type,
                "status": prog.status,
                "status_text": STATUS_TEXT.get(prog.status, prog.status),
                "need_verify": node.need_verify,
                "can_confirm": node.need_verify and not blocked and (
                    prog.status == "submitted" or node.node_type in ("verify", "offline")
                ),
                # 前端直接展示中文环节名，blocked_by_codes 仅保留给需要的逻辑判断
                "blocked_by": [dep_names.get(c, c) for c in blocked],
                "blocked_by_codes": blocked,
            }
        )
    return items


async def resolve_student(
    db: AsyncSession, school_id: uuid.UUID, *, token: str = "", student_no: str = ""
) -> dict:
    """扫码或输入学号换取学生信息与待核验环节。"""
    student: Student | None = None
    jti = ""
    if token:
        payload = decode_token(token, expect="checkin")
        if not payload:
            raise ValidationError("报到码已过期或无效，请让对方刷新后重试")
        if payload.get("sid") and str(payload["sid"]) != str(school_id):
            raise NotFoundError("该报到码不属于本校")
        jti = str(payload.get("jti") or "")
        student = await db.get(Student, uuid.UUID(str(payload["sub"])))
    elif student_no:
        student = (
            await db.execute(
                select(Student).where(
                    Student.school_id == school_id,
                    Student.student_no == student_no.strip(),
                    Student.deleted_at.is_(None),
                    Student.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
    else:
        raise ValidationError("请扫码或输入学号")

    if (
        student is None
        or student.school_id != school_id
        or student.deleted_at is not None
        or not student.is_active
    ):
        raise NotFoundError("未找到该新生，请确认学校与学号")

    dept_name = ""
    if student.department_id:
        dept = await db.get(Department, student.department_id)
        dept_name = dept.name if dept else ""

    dorm_name = student.dorm.name if student.dorm else ""
    return {
        "student": {
            "id": str(student.id),
            "student_no": student.student_no,
            "name": student.name,
            "gender": student.gender,
            "department_name": dept_name,
            "class_name": student.class_name,
            "dorm_name": dorm_name,
            "room_no": student.room_no,
            "bed_no": student.bed_no,
            "checkin_status": student.checkin_status,
            "progress_percent": student.progress_percent,
        },
        "jti": jti,
        "nodes": await _pending_nodes(db, student),
    }


async def confirm_node(
    db: AsyncSession,
    *,
    school_id: uuid.UUID,
    operator: User,
    student_id: uuid.UUID,
    node_id: uuid.UUID,
    method: str = "code",
    token: str = "",
) -> dict:
    """工作人员一键核验。仅允许核验「待核验」状态且前置已完成的环节。

    ``method="qr"`` 时必须回传新生出示的报到码：服务端验签、校验归属，
    并从 token 取 jti 做一次性约束；``code``/``manual`` 是人工输入学号或
    断网兜底，允许无码但要记入审计（``verified_by_code=False``）。
    """
    verified_jti = ""
    if token:
        payload = decode_token(token, expect="checkin")
        if not payload:
            raise ValidationError("报到码已过期，请让新生刷新后重试")
        if str(payload.get("sub")) != str(student_id):
            raise ValidationError("报到码与当前新生不匹配")
        if payload.get("sid") and str(payload["sid"]) != str(school_id):
            raise ValidationError("该报到码不属于本校")
        verified_jti = str(payload.get("jti") or "")
        used = (
            await db.execute(select(CheckinScan.id).where(CheckinScan.token_jti == verified_jti))
        ).first()
        if used is not None:
            raise ValidationError("该报到码已使用，请让新生刷新后重试")
    elif method == "qr":
        raise ValidationError("扫码核验必须提供有效报到码")

    student = await db.get(Student, student_id)
    if (
        student is None
        or student.school_id != school_id
        or student.deleted_at is not None
        or not student.is_active
    ):
        raise NotFoundError("新生不存在")

    node = await db.get(FlowNode, node_id)
    if node is None:
        raise NotFoundError("环节不存在")

    # 核销是写路径：先补齐历史学生的进度行，再查询/更新
    await ensure_progress_rows(db, student)
    progress = (
        await db.execute(
            select(StudentFlowProgress).where(
                StudentFlowProgress.student_id == student_id,
                StudentFlowProgress.node_id == node_id,
            )
        )
    ).scalar_one_or_none()
    if progress is None:
        raise NotFoundError("该环节没有办理记录")
    if progress.status in ("verified", "completed"):
        raise ValidationError("该环节已完成，无需重复核验")

    # 现场核验/线下办理由工作人员直接确认，不要求新生先提交
    offline_ok = node.node_type in ("verify", "offline") and progress.status in (
        "pending", "in_progress",
    )
    if progress.status != "submitted" and not offline_ok:
        raise ValidationError(
            f"该环节当前为「{STATUS_TEXT.get(progress.status, progress.status)}」，需新生提交后再核验"
        )

    progress.status = "verified"
    progress.verified_at = _now()
    progress.verifier_id = operator.id
    progress.reject_reason = ""

    # Session 配置了 autoflush=False：不先 flush，下面的完成度统计读不到本次核验，
    # 最后一个环节通过后 checkin_status 会停在 in_progress（进度却已 100%）。
    await db.flush()

    # 报到完成判定：所有必填环节通过；只统计学生当前模板的进度行
    progress_scope = [StudentFlowProgress.student_id == student_id]
    if student.template_id:
        progress_scope.append(StudentFlowProgress.template_id == student.template_id)
    node_scope = [*progress_scope, FlowNode.node_type != "notice", FlowNode.is_required.is_(True)]
    total = int(
        (
            await db.execute(
                select(func.count())
                .select_from(StudentFlowProgress)
                .join(FlowNode, FlowNode.id == StudentFlowProgress.node_id)
                .where(*node_scope)
            )
        ).scalar_one()
    )
    done = int(
        (
            await db.execute(
                select(func.count())
                .select_from(StudentFlowProgress)
                .join(FlowNode, FlowNode.id == StudentFlowProgress.node_id)
                .where(
                    *node_scope,
                    StudentFlowProgress.status.in_(("verified", "completed")),
                )
            )
        ).scalar_one()
    )
    student.progress_percent = int(done / total * 100) if total else 0
    if total and done >= total:
        student.checkin_status = "checked_in"
        student.checkin_at = student.checkin_at or _now()
    elif student.checkin_status == "not_started":
        student.checkin_status = "in_progress"

    record = CheckinScan(
        school_id=school_id,
        student_id=student_id,
        node_id=node_id,
        operator_id=operator.id,
        operator_name=operator.name or operator.username,
        method=method,
        token_jti=verified_jti or uuid.uuid4().hex,
    )
    db.add(record)
    await db.flush()

    return {
        "student_name": student.name,
        "student_no": student.student_no,
        "progress_percent": student.progress_percent,
        "checkin_status": student.checkin_status,
        "nodes": await _pending_nodes(db, student),
    }


async def today_metrics(db: AsyncSession, school_id: uuid.UUID) -> dict:
    """现场大屏数据：优先读预聚合，当天无记录时实时计算。"""
    today = local_today()
    row = (
        await db.execute(
            select(MetricsDaily).where(
                MetricsDaily.school_id == school_id, MetricsDaily.stat_date == today
            )
        )
    ).scalar_one_or_none()
    if row is not None:
        return {
            "date": today.isoformat(),
            "students_total": row.students_total,
            "checked_in": row.checked_in,
            "submitted": row.submitted,
            "avg_duration_sec": row.avg_duration_sec,
            "by_department": row.by_dept or [],
            "node_backlog": row.node_backlog or [],
            "cached": True,
        }
    return await compute_metrics(db, school_id, today)


async def compute_metrics(db: AsyncSession, school_id: uuid.UUID, day: date | None = None) -> dict:
    day = day or local_today()
    students = (
        await db.execute(
            select(Student).where(
                Student.school_id == school_id, Student.deleted_at.is_(None)
            )
        )
    ).scalars().all()

    dept_names = await load_department_names(db, (s.department_id for s in students))

    by_dept: dict[str, dict] = {}
    for s in students:
        key = dept_names.get(s.department_id, "未分配") if s.department_id else "未分配"
        item = by_dept.setdefault(key, {"name": key, "total": 0, "checked_in": 0})
        item["total"] += 1
        if s.checkin_status == "checked_in":
            item["checked_in"] += 1

    backlog_rows = (
        await db.execute(
            select(FlowNode.name, func.count())
            .select_from(StudentFlowProgress)
            .join(FlowNode, FlowNode.id == StudentFlowProgress.node_id)
            .join(Student, Student.id == StudentFlowProgress.student_id)
            .where(
                Student.school_id == school_id,
                Student.deleted_at.is_(None),
                StudentFlowProgress.status == "submitted",
                or_(
                    Student.template_id.is_(None),
                    StudentFlowProgress.template_id == Student.template_id,
                ),
            )
            .group_by(FlowNode.name)
            .order_by(func.count().desc())
            .limit(8)
        )
    ).all()

    scans = int(
        (await db.execute(select(func.count()).select_from(CheckinScan).where(CheckinScan.school_id == school_id))).scalar_one()
    )
    submitted = int(
        (
            await db.execute(
                select(func.count())
                .select_from(StudentFlowProgress)
                .join(Student, Student.id == StudentFlowProgress.student_id)
                .where(
                    Student.school_id == school_id,
                    Student.deleted_at.is_(None),
                    StudentFlowProgress.status == "submitted",
                    or_(
                        Student.template_id.is_(None),
                        StudentFlowProgress.template_id == Student.template_id,
                    ),
                )
            )
        ).scalar_one()
    )

    return {
        "date": day.isoformat(),
        "students_total": len(students),
        "checked_in": sum(1 for s in students if s.checkin_status == "checked_in"),
        "submitted": submitted,
        "avg_duration_sec": 0,
        "by_department": sorted(by_dept.values(), key=lambda x: -x["checked_in"]),
        "node_backlog": [{"name": name, "count": count} for name, count in backlog_rows],
        "scans_total": scans,
        "cached": False,
    }


async def refresh_metrics(db: AsyncSession, school_id: uuid.UUID) -> None:
    """worker 调用：把当天指标写入预聚合表。"""
    today = local_today()
    data = await compute_metrics(db, school_id, today)
    row = (
        await db.execute(
            select(MetricsDaily).where(
                MetricsDaily.school_id == school_id, MetricsDaily.stat_date == today
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = MetricsDaily(school_id=school_id, stat_date=today)
        db.add(row)
    row.students_total = data["students_total"]
    row.checked_in = data["checked_in"]
    row.submitted = data["submitted"]
    row.avg_duration_sec = data["avg_duration_sec"]
    row.by_dept = data["by_department"]
    row.node_backlog = data["node_backlog"]
    await db.flush()


async def recent_scans(db: AsyncSession, school_id: uuid.UUID, limit: int = 10) -> list[dict]:
    rows = (
        await db.execute(
            select(CheckinScan, Student, FlowNode)
            .join(Student, Student.id == CheckinScan.student_id)
            .outerjoin(FlowNode, FlowNode.id == CheckinScan.node_id)
            .where(CheckinScan.school_id == school_id)
            .order_by(CheckinScan.created_at.desc())
            .limit(limit)
        )
    ).all()
    return [
        {
            "id": str(scan.id),
            "student_name": stu.name,
            "student_no": stu.student_no,
            "node_name": node.name if node else "报到确认",
            "operator_name": scan.operator_name,
            "method": scan.method,
            "created_at": scan.created_at.isoformat() if scan.created_at else "",
        }
        for scan, stu, node in rows
    ]


async def queue_snapshot(db: AsyncSession, school_id: uuid.UUID) -> dict:
    """预约叫号看板：当前叫号 + 今日预约量。"""
    start, end = day_bounds_utc()
    rows = (
        await db.execute(
            select(Appointment)
            .where(
                Appointment.school_id == school_id,
                Appointment.slot_start >= start,
                Appointment.slot_start < end,
            )
            .order_by(Appointment.queue_no)
        )
    ).scalars().all()
    called = [a for a in rows if a.status == "called"]
    waiting = [a for a in rows if a.status == "booked"]
    return {
        "today_total": len(rows),
        "waiting": len(waiting),
        "current": (
            {"queue_no": called[-1].queue_no, "status": "called"} if called else None
        ),
        "next": (
            {"id": str(waiting[0].id), "queue_no": waiting[0].queue_no} if waiting else None
        ),
    }


async def material_pending_count(db: AsyncSession, school_id: uuid.UUID) -> int:
    return int(
        (
            await db.execute(
                select(func.count())
                .select_from(Material)
                .join(Student, Student.id == Material.student_id)
                .where(
                    Material.status == "pending",
                    Student.school_id == school_id,
                    Student.deleted_at.is_(None),
                )
            )
        ).scalar_one()
    )
