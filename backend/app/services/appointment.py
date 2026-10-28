"""环节预约与现场叫号。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.models import Appointment, FlowNode, Student

SLOT_MINUTES = 30
SLOT_CAPACITY = 20


def _now() -> datetime:
    return datetime.now(UTC)


def next_slots(count: int = 6) -> list[datetime]:
    """从下一个整半点开始的时段列表。"""
    now = _now()
    base = now.replace(minute=0 if now.minute < 30 else 30, second=0, microsecond=0)
    if base <= now:
        base += timedelta(minutes=SLOT_MINUTES)
    return [base + timedelta(minutes=SLOT_MINUTES * i) for i in range(count)]


async def list_slots(db: AsyncSession, school_id: uuid.UUID, node_id: uuid.UUID) -> list[dict]:
    node = await db.get(FlowNode, node_id)
    if node is None:
        raise NotFoundError("环节不存在")
    slots = next_slots()
    counts = dict(
        (
            await db.execute(
                select(Appointment.slot_start, func.count())
                .where(
                    Appointment.school_id == school_id,
                    Appointment.node_id == node_id,
                    Appointment.slot_start.in_(slots),
                    Appointment.status != "canceled",
                )
                .group_by(Appointment.slot_start)
            )
        ).all()
    )
    return [
        {
            "slot_start": slot.isoformat(),
            "label": slot.strftime("%H:%M"),
            "booked": counts.get(slot, 0),
            "capacity": SLOT_CAPACITY,
            "available": counts.get(slot, 0) < SLOT_CAPACITY,
        }
        for slot in slots
    ]


async def book(db: AsyncSession, student: Student, node_id: uuid.UUID, slot_start: datetime) -> Appointment:
    # 前端可能提交不带时区的本地时间（如 2026-10-26T09:00:00），
    # 直接与 aware 的 _now() 比较会抛 TypeError 变成 500；统一按 UTC 解释。
    if slot_start.tzinfo is None:
        slot_start = slot_start.replace(tzinfo=UTC)
    if slot_start < _now():
        raise ValidationError("该时段已过期，请选择后续时段")

    exists = (
        await db.execute(
            select(Appointment).where(
                Appointment.student_id == student.id,
                Appointment.node_id == node_id,
                Appointment.slot_start == slot_start,
            )
        )
    ).scalar_one_or_none()
    if exists is not None:
        raise ConflictError("该时段已预约，请勿重复提交")

    taken = int(
        (
            await db.execute(
                select(func.count())
                .select_from(Appointment)
                .where(
                    Appointment.school_id == student.school_id,
                    Appointment.node_id == node_id,
                    Appointment.slot_start == slot_start,
                    Appointment.status != "canceled",
                )
            )
        ).scalar_one()
    )
    if taken >= SLOT_CAPACITY:
        raise ConflictError("该时段已约满，请选择其他时段")

    queue_no = taken + 1
    row = Appointment(
        school_id=student.school_id,
        student_id=student.id,
        node_id=node_id,
        slot_start=slot_start,
        queue_no=queue_no,
        status="booked",
    )
    db.add(row)
    await db.flush()
    return row


async def my_appointments(db: AsyncSession, student: Student) -> list[dict]:
    rows = (
        await db.execute(
            select(Appointment, FlowNode)
            .join(FlowNode, FlowNode.id == Appointment.node_id)
            .where(Appointment.student_id == student.id)
            .order_by(Appointment.slot_start.desc())
            .limit(20)
        )
    ).all()
    return [
        {
            "id": str(a.id),
            "node_id": str(a.node_id),
            "node_name": node.name,
            "slot_start": a.slot_start.isoformat(),
            "slot_label": a.slot_start.strftime("%m-%d %H:%M"),
            "queue_no": a.queue_no,
            "status": a.status,
        }
        for a, node in rows
    ]


async def call_next(db: AsyncSession, school_id: uuid.UUID, appointment_id: uuid.UUID) -> dict:
    row = await db.get(Appointment, appointment_id)
    if row is None or row.school_id != school_id:
        raise NotFoundError("预约不存在")
    if row.status == "done":
        raise ValidationError("该预约已完成")
    row.status = "called"
    row.called_at = _now()
    await db.flush()
    student = await db.get(Student, row.student_id)
    node = await db.get(FlowNode, row.node_id)
    return {
        "id": str(row.id),
        "queue_no": row.queue_no,
        "student_name": student.name if student else "",
        "student_no": student.student_no if student else "",
        "node_name": node.name if node else "",
        "status": row.status,
    }


async def finish(db: AsyncSession, school_id: uuid.UUID, appointment_id: uuid.UUID) -> dict:
    row = await db.get(Appointment, appointment_id)
    if row is None or row.school_id != school_id:
        raise NotFoundError("预约不存在")
    row.status = "done"
    row.finished_at = _now()
    await db.flush()
    return {"id": str(row.id), "status": row.status}


async def list_today(db: AsyncSession, school_id: uuid.UUID) -> list[dict]:
    start = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    rows = (
        await db.execute(
            select(Appointment, Student, FlowNode)
            .join(Student, Student.id == Appointment.student_id)
            .join(FlowNode, FlowNode.id == Appointment.node_id)
            .where(
                Appointment.school_id == school_id,
                Appointment.slot_start >= start,
                Appointment.slot_start < end,
            )
            .order_by(Appointment.slot_start, Appointment.queue_no)
        )
    ).all()
    return [
        {
            "id": str(a.id),
            "student_name": s.name,
            "student_no": s.student_no,
            "node_name": n.name,
            "slot_label": a.slot_start.strftime("%H:%M"),
            "queue_no": a.queue_no,
            "status": a.status,
        }
        for a, s, n in rows
    ]
