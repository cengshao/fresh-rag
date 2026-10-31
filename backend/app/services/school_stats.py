"""学校列表的聚合统计。

用固定条数的 GROUP BY 查询代替「逐校循环 count」——N 所学校若逐校统计会产生 4N 次查询。
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.policies import USABLE_SCHOOL_STATUS
from app.models import (
    Campus,
    Department,
    FlowTemplate,
    KbChunk,
    KbDocument,
    School,
    Student,
)


async def school_stats_map(db: AsyncSession) -> dict[uuid.UUID, dict]:
    campus_map: dict[uuid.UUID, int] = {}
    for sid, cnt in (
        await db.execute(
            select(Campus.school_id, func.count()).group_by(Campus.school_id)
        )
    ).all():
        campus_map[sid] = int(cnt)

    checked_map: dict[uuid.UUID, int] = {}
    rows = (
        await db.execute(
            select(Student.school_id, func.count()).group_by(Student.school_id)
        )
    ).all()
    student_map = {sid: int(cnt) for sid, cnt in rows}

    checked_rows = (
        await db.execute(
            select(Student.school_id, func.count())
            .where(Student.checkin_status == "checked_in")
            .group_by(Student.school_id)
        )
    ).all()
    checked_map = {sid: int(cnt) for sid, cnt in checked_rows}

    dept_rows = (
        await db.execute(
            select(Department.school_id, func.count()).group_by(Department.school_id)
        )
    ).all()
    dept_map = {sid: int(cnt) for sid, cnt in dept_rows}

    doc_rows = (
        await db.execute(
            select(KbDocument.school_id, func.count()).group_by(KbDocument.school_id)
        )
    ).all()
    doc_map = {sid: int(cnt) for sid, cnt in doc_rows}

    flow_rows = (
        await db.execute(
            select(FlowTemplate.school_id, func.count())
            .where(FlowTemplate.is_active.is_(True))
            .group_by(FlowTemplate.school_id)
        )
    ).all()
    flow_map = {sid: int(cnt) for sid, cnt in flow_rows}

    return {
        sid: {
            "campus_count": campus_map.get(sid, 0),
            "student_count": student_map.get(sid, 0),
            "checked_in_count": checked_map.get(sid, 0),
            "department_count": dept_map.get(sid, 0),
            "document_count": doc_map.get(sid, 0),
            "flow_status": "active" if flow_map.get(sid) else "none",
        }
        for sid in set(campus_map) | set(student_map) | set(dept_map) | set(doc_map)
    }


async def list_schools(db: AsyncSession) -> list[tuple[School, dict]]:
    schools = (await db.execute(select(School).order_by(School.created_at.desc()))).scalars().all()
    stats = await school_stats_map(db)
    return [
        (
            s,
            stats.get(
                s.id,
                {
                    "campus_count": 0, "student_count": 0, "checked_in_count": 0,
                    "department_count": 0, "document_count": 0, "flow_status": "none",
                },
            ),
        )
        for s in schools
    ]


async def platform_summary(db: AsyncSession) -> dict:
    school_total = int((await db.execute(select(func.count()).select_from(School))).scalar_one())
    active_total = int(
        (
            await db.execute(
                select(func.count())
                .select_from(School)
                .where(School.status.in_(USABLE_SCHOOL_STATUS))
            )
        ).scalar_one()
    )
    student_total = int((await db.execute(select(func.count()).select_from(Student))).scalar_one())
    checked_total = int(
        (
            await db.execute(
                select(func.count()).select_from(Student).where(Student.checkin_status == "checked_in")
            )
        ).scalar_one()
    )
    doc_total = int((await db.execute(select(func.count()).select_from(KbDocument))).scalar_one())
    chunk_total = int((await db.execute(select(func.count()).select_from(KbChunk))).scalar_one())
    return {
        "school_count": school_total,
        "active_school_count": active_total,
        "student_count": student_total,
        "checked_in_count": checked_total,
        "checkin_rate": round(checked_total / student_total * 100, 1) if student_total else 0.0,
        "document_count": doc_total,
        "chunk_count": chunk_total,
    }
