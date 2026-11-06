"""报表与预警：多维聚合 + 未报到名单。

聚合尽量下推到 SQL，避免把上万名新生读进内存；
环节漏斗单独按 node 分组统计，供管理端画出漏斗图。
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import local_today, to_local
from app.models import (
    Department,
    FlowNode,
    School,
    Student,
    StudentFlowProgress,
)
from app.services.lookups import load_department_names

DONE = ("verified", "completed")
# 预警名单单次返回上限：超过则在 SQL 层截断，count 仍返回真实总数
AT_RISK_LIMIT = 2000


async def overview(
    db: AsyncSession,
    school_id: uuid.UUID,
    *,
    campus_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
) -> dict:
    filters = [Student.school_id == school_id, Student.deleted_at.is_(None)]
    if campus_id:
        filters.append(Student.campus_id == campus_id)
    # 院系管理员只能看本院系，报表口径必须与列表一致
    if department_id:
        filters.append(Student.department_id == department_id)

    totals = (
        await db.execute(
            select(
                func.count().label("total"),
                func.coalesce(
                    func.sum(case((Student.checkin_status == "checked_in", 1), else_=0)), 0
                ).label("checked_in"),
                func.coalesce(
                    func.sum(case((Student.checkin_status == "in_progress", 1), else_=0)), 0
                ).label("in_progress"),
                func.coalesce(func.avg(Student.progress_percent), 0).label("avg_percent"),
            )
            .select_from(Student)
            .where(*filters)
        )
    ).one()
    total = int(totals.total or 0)
    checked_in = int(totals.checked_in or 0)
    in_progress = int(totals.in_progress or 0)
    not_started = total - checked_in - in_progress
    avg_percent = round(float(totals.avg_percent or 0), 1)

    dept_rows = (
        await db.execute(
            select(
                Student.department_id,
                func.count().label("total"),
                func.coalesce(
                    func.sum(case((Student.checkin_status == "checked_in", 1), else_=0)), 0
                ).label("checked_in"),
                func.coalesce(
                    func.sum(case((Student.checkin_status == "in_progress", 1), else_=0)), 0
                ).label("in_progress"),
                func.coalesce(func.sum(Student.progress_percent), 0).label("percent_sum"),
            )
            .select_from(Student)
            .where(*filters)
            .group_by(Student.department_id)
        )
    ).all()

    dept_names = await load_department_names(
        db, (row.department_id for row in dept_rows)
    )

    departments: list[dict[str, Any]] = []
    for row in dept_rows:
        count = int(row.total or 0)
        checked = int(row.checked_in or 0)
        progress_sum = float(row.percent_sum or 0)
        departments.append(
            {
                "department": (
                    dept_names.get(row.department_id, "未分配") if row.department_id else "未分配"
                ),
                "total": count,
                "checked_in": checked,
                "in_progress": int(row.in_progress or 0),
                "not_started": count - checked - int(row.in_progress or 0),
                "rate": round(checked / max(count, 1) * 100, 1),
                "avg_percent": round(progress_sum / max(count, 1), 1),
            }
        )
    departments.sort(key=lambda d: float(d["rate"]), reverse=True)

    # 环节漏斗：每个环节有多少人完成；按节点 ID 分组，避免不同版本的同名节点被合并
    funnel_rows = (
        await db.execute(
            select(
                FlowNode.id,
                FlowNode.name,
                FlowNode.order_no,
                func.count(StudentFlowProgress.id).label("done"),
            )
            .join(StudentFlowProgress, StudentFlowProgress.node_id == FlowNode.id)
            .join(Student, Student.id == StudentFlowProgress.student_id)
            .where(
                *filters,
                StudentFlowProgress.status.in_(DONE),
                # 只统计学生当前模板的进度，避免历史版本同名节点被合并
                or_(
                    Student.template_id.is_(None),
                    StudentFlowProgress.template_id == Student.template_id,
                ),
            )
            .group_by(FlowNode.id, FlowNode.name, FlowNode.order_no)
            .order_by(FlowNode.order_no)
        )
    ).all()

    # 报到趋势按本地自然日统计（库里存 UTC，直接 date() 会跨时区错一天）
    checkin_times = (
        await db.execute(
            select(Student.checkin_at).where(*filters, Student.checkin_at.is_not(None))
        )
    ).scalars().all()
    trend_counts: dict[str, int] = {}
    for ts in checkin_times:
        local = to_local(ts)
        if local is None:
            continue
        day = local.date().isoformat()
        trend_counts[day] = trend_counts.get(day, 0) + 1

    return {
        "total": total,
        "checked_in": checked_in,
        "in_progress": in_progress,
        "not_started": not_started,
        "rate": round(checked_in / total * 100, 1) if total else 0,
        "avg_percent": avg_percent,
        "departments": departments,
        "funnel": [
            {"name": r[1], "order_no": r[2], "done": int(r[3])} for r in funnel_rows
        ],
        "trend": [
            {"date": day, "count": count}
            for day, count in sorted(trend_counts.items())[-14:]
        ],
    }


async def at_risk(
    db: AsyncSession,
    school_id: uuid.UUID,
    *,
    department_id: uuid.UUID | None = None,
    limit: int = AT_RISK_LIMIT,
) -> dict:
    school = await db.get(School, school_id)
    # 「未完成报到」的条件全部下推，避免捞出全量在校生再在 Python 里筛
    cond = [
        Student.school_id == school_id,
        Student.deleted_at.is_(None),
        Student.checkin_status != "checked_in",
        Student.is_active.is_(True),
        func.coalesce(Student.progress_percent, 0) < 60,
    ]
    if department_id:
        cond.append(Student.department_id == department_id)

    total = int(
        (await db.execute(select(func.count()).select_from(Student).where(*cond))).scalar_one()
    )
    stmt = (
        select(Student, Department.name)
        .outerjoin(Department, Department.id == Student.department_id)
        .where(*cond)
        .order_by(Student.progress_percent)
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()

    today = local_today()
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
    ]
    return {
        "stage": stage,
        "report_start": school.report_start.isoformat() if school and school.report_start else "",
        "report_end": school.report_end.isoformat() if school and school.report_end else "",
        "count": total,
        "truncated": total > len(items),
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
    return local_today().isoformat()


async def checklist_progress(db: AsyncSession, school_id: uuid.UUID) -> dict:
    """按状态统计进度记录，供大屏/仪表盘复用。"""
    rows = (
        await db.execute(
            select(StudentFlowProgress.status, func.count())
            .join(Student, Student.id == StudentFlowProgress.student_id)
            .where(
                Student.school_id == school_id,
                Student.deleted_at.is_(None),
                or_(
                    Student.template_id.is_(None),
                    StudentFlowProgress.template_id == Student.template_id,
                ),
            )
            .group_by(StudentFlowProgress.status)
        )
    ).all()
    return {status: int(count) for status, count in rows}
