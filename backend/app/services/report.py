"""报表与预警：多维聚合 + 未报到名单。

聚合尽量下推到 SQL，避免把上万名新生读进内存；
环节漏斗单独按 node 分组统计，供管理端画出漏斗图。
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Department, FlowNode, School, Student, StudentFlowProgress,
)

DONE = ("verified", "completed")


async def overview(
    db: AsyncSession,
    school_id: uuid.UUID,
    *,
    campus_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
) -> dict:
    base = select(Student).where(Student.school_id == school_id)
    if campus_id:
        base = base.where(Student.campus_id == campus_id)
    # 院系管理员只能看本院系，报表口径必须与列表一致
    if department_id:
        base = base.where(Student.department_id == department_id)
    rows = (await db.execute(base)).scalars().all()

    total = len(rows)
    checked_in = sum(1 for s in rows if s.checkin_status == "checked_in")
    in_progress = sum(1 for s in rows if s.checkin_status == "in_progress")
    not_started = total - checked_in - in_progress
    avg_percent = round(sum(s.progress_percent or 0 for s in rows) / total, 1) if total else 0

    dept_ids = {s.department_id for s in rows if s.department_id}
    dept_names: dict[uuid.UUID, str] = {}
    if dept_ids:
        depts = (
            await db.execute(select(Department).where(Department.id.in_(dept_ids)))
        ).scalars().all()
        dept_names = {d.id: d.name for d in depts}

    by_dept: dict[str, dict] = {}
    for student in rows:
        key = str(student.department_id or "unassigned")
        bucket = by_dept.setdefault(
            key,
            {
                "department": dept_names.get(student.department_id, "未分配") if student.department_id else "未分配",
                "total": 0, "checked_in": 0, "in_progress": 0, "not_started": 0,
                "percent_sum": 0.0,
            },
        )
        bucket["total"] += 1
        bucket["percent_sum"] += student.progress_percent or 0
        if student.checkin_status == "checked_in":
            bucket["checked_in"] += 1
        elif student.checkin_status == "in_progress":
            bucket["in_progress"] += 1
        else:
            bucket["not_started"] += 1

    departments = []
    for bucket in by_dept.values():
        count = max(bucket["total"], 1)
        departments.append(
            {
                "department": bucket["department"],
                "total": bucket["total"],
                "checked_in": bucket["checked_in"],
                "in_progress": bucket["in_progress"],
                "not_started": bucket["not_started"],
                "rate": round(bucket["checked_in"] / count * 100, 1),
                "avg_percent": round(bucket["percent_sum"] / count, 1),
            }
        )
    departments.sort(key=lambda d: d["rate"], reverse=True)

    # 环节漏斗：每个环节有多少人完成
    funnel_rows = (
        await db.execute(
            select(
                FlowNode.name,
                FlowNode.order_no,
                func.count(StudentFlowProgress.id).label("done"),
            )
            .join(StudentFlowProgress, StudentFlowProgress.node_id == FlowNode.id)
            .join(Student, Student.id == StudentFlowProgress.student_id)
            .where(Student.school_id == school_id, StudentFlowProgress.status.in_(DONE))
            .group_by(FlowNode.name, FlowNode.order_no)
            .order_by(FlowNode.order_no)
        )
    ).all()

    # 近 7 天报到趋势
    trend_rows = (
        await db.execute(
            select(
                func.date(Student.checkin_at).label("d"),
                func.count().label("c"),
            )
            .where(Student.school_id == school_id, Student.checkin_at.is_not(None))
            .group_by(func.date(Student.checkin_at))
            .order_by(func.date(Student.checkin_at))
        )
    ).all()

    return {
        "total": total,
        "checked_in": checked_in,
        "in_progress": in_progress,
        "not_started": not_started,
        "rate": round(checked_in / total * 100, 1) if total else 0,
        "avg_percent": avg_percent,
        "departments": departments,
        "funnel": [
            {"name": r[0], "order_no": r[1], "done": int(r[2])} for r in funnel_rows
        ],
        "trend": [{"date": str(r[0]), "count": int(r[1])} for r in trend_rows[-14:]],
    }


async def at_risk(
    db: AsyncSession, school_id: uuid.UUID, *, department_id: uuid.UUID | None = None
) -> dict:
    school = await db.get(School, school_id)
    stmt = (
        select(Student, Department.name)
        .outerjoin(Department, Department.id == Student.department_id)
        .where(
            Student.school_id == school_id,
            Student.checkin_status != "checked_in",
            Student.is_active.is_(True),
        )
    )
    if department_id:
        stmt = stmt.where(Student.department_id == department_id)
    rows = (await db.execute(stmt.order_by(Student.progress_percent))).all()

    today = datetime.now(timezone.utc).date()
    stage = "未开始"
    if school and school.report_start:
        start = school.report_start
        end = school.report_end or start
        if today < start:
            stage = "报到前"
        elif today <= end:
            stage = "报到中"
        else:
            stage = "报到已结束"

    items = [
        {
            "student_id": str(s.id),
            "name": s.name,
            "student_no": s.student_no,
            "phone": s.phone,
            "department": dept or "未分配",
            "class_name": s.class_name,
            "percent": s.progress_percent or 0,
            "checkin_status": s.checkin_status,
        }
        for s, dept in rows
        if (s.progress_percent or 0) < 60
    ]
    return {
        "stage": stage,
        "report_start": school.report_start.isoformat() if school and school.report_start else "",
        "report_end": school.report_end.isoformat() if school and school.report_end else "",
        "count": len(items),
        "items": items,
    }


async def export_rows(
    db: AsyncSession, school_id: uuid.UUID, *, department_id: uuid.UUID | None = None
) -> list[list[str]]:
    data = await overview(db, school_id, department_id=department_id)
    rows: list[list[str]] = [["院系", "应报到", "已报到", "办理中", "未开始", "完成率(%)", "平均完成度(%)"]]
    for d in data["departments"]:
        rows.append([
            d["department"], str(d["total"]), str(d["checked_in"]),
            str(d["in_progress"]), str(d["not_started"]),
            str(d["rate"]), str(d["avg_percent"]),
        ])
    rows.append([])
    rows.append(["环节", "序号", "已完成人数"])
    for f in data["funnel"]:
        rows.append([f["name"], str(f["order_no"]), str(f["done"])])
    return rows


def today_str() -> str:
    return date.today().isoformat()


async def checklist_progress(db: AsyncSession, school_id: uuid.UUID) -> dict:
    """按状态统计进度记录，供大屏/仪表盘复用。"""
    rows = (
        await db.execute(
            select(StudentFlowProgress.status, func.count())
            .join(Student, Student.id == StudentFlowProgress.student_id)
            .where(Student.school_id == school_id)
            .group_by(StudentFlowProgress.status)
        )
    ).all()
    return {status: int(count) for status, count in rows}
