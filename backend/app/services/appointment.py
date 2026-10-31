"""环节预约与现场叫号。"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.timeutil import day_bounds_utc, local_now, local_tz, to_local, to_utc
from app.models import Appointment, FlowNode, FlowTemplate, Student

SLOT_MINUTES = 30
SLOT_CAPACITY = 20


def _now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    """SQLite 读回的时间可能不带时区，统一按 UTC 处理后再参与比较。"""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def next_slots(count: int = 6) -> list[datetime]:
    """从下一个整半点开始的时段列表（按本地时区对齐，存储为 UTC）。"""
    now = local_now()
    base = now.replace(minute=0 if now.minute < 30 else 30, second=0, microsecond=0)
    if base <= now:
        base += timedelta(minutes=SLOT_MINUTES)
    return [
        (base + timedelta(minutes=SLOT_MINUTES * i)).astimezone(UTC) for i in range(count)
    ]


async def _node_for_student(
    db: AsyncSession, student: Student, node_id: uuid.UUID
) -> FlowNode:
    node = (
        await db.execute(
            select(FlowNode)
            .join(FlowTemplate, FlowTemplate.id == FlowNode.template_id)
            .where(
                FlowNode.id == node_id,
                FlowTemplate.school_id == student.school_id,
                FlowTemplate.campus_id == student.campus_id,
            )
        )
    ).scalar_one_or_none()
    if node is None:
        raise NotFoundError("环节不存在")
    return node


def _slot_lock_key(
    school_id: uuid.UUID, node_id: uuid.UUID, slot_start: datetime
) -> int:
    """跨进程稳定的 advisory lock key，用于串行化同一时段的名额与排队号计算。"""
    raw = f"{school_id}:{node_id}:{slot_start.isoformat()}".encode()
    value = int(hashlib.sha256(raw).hexdigest()[:16], 16)
    return value if value < 2**63 else value - 2**64


async def _lock_slot(
    db: AsyncSession, school_id: uuid.UUID, node_id: uuid.UUID, slot_start: datetime
) -> None:
    if db.bind is None or db.bind.dialect.name != "postgresql":
        return
    key = _slot_lock_key(school_id, node_id, slot_start)
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": key})


async def list_slots(db: AsyncSession, student: Student, node_id: uuid.UUID) -> list[dict]:
    await _node_for_student(db, student, node_id)
    slots = next_slots()
    counts = {
        _as_utc(slot): count
        for slot, count in (
            await db.execute(
                select(Appointment.slot_start, func.count())
                .where(
                    Appointment.school_id == student.school_id,
                    Appointment.node_id == node_id,
                    Appointment.slot_start.in_(slots),
                    Appointment.status != "canceled",
                )
                .group_by(Appointment.slot_start)
            )
        ).all()
    }
    return [
        {
            "slot_start": slot.isoformat(),
            "label": slot.astimezone(local_tz()).strftime("%H:%M"),
            "booked": counts.get(slot, 0),
            "capacity": SLOT_CAPACITY,
            "available": counts.get(slot, 0) < SLOT_CAPACITY,
        }
        for slot in slots
    ]


async def book(db: AsyncSession, student: Student, node_id: uuid.UUID, slot_start: datetime) -> Appointment:
    await _node_for_student(db, student, node_id)
    # 浏览器 <input type="datetime-local"> 提交的是本地时间，按本地时区解释后统一存 UTC
    slot_start = to_utc(slot_start)
    if slot_start < _now():
        raise ValidationError("该时段已过期，请选择后续时段")

    # 同一时段的名额与排队号必须串行计算，否则并发下会重复排队号、突破容量
    await _lock_slot(db, student.school_id, node_id, slot_start)

    exists = (
        await db.execute(
            select(Appointment).where(
                Appointment.student_id == student.id,
                Appointment.node_id == node_id,
                Appointment.slot_start == slot_start,
                Appointment.status != "canceled",
            )
        )
    ).scalars().first()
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

    max_queue = int(
        (
            await db.execute(
                select(func.coalesce(func.max(Appointment.queue_no), 0)).where(
                    Appointment.school_id == student.school_id,
                    Appointment.node_id == node_id,
                    Appointment.slot_start == slot_start,
                )
            )
        ).scalar_one()
    )
    queue_no = max_queue + 1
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
            .where(
                Appointment.student_id == student.id,
                Appointment.school_id == student.school_id,
            )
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
            "slot_label": (to_local(a.slot_start) or a.slot_start).strftime("%m-%d %H:%M"),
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
    start, end = day_bounds_utc()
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
            "slot_label": (to_local(a.slot_start) or a.slot_start).strftime("%H:%M"),
            "queue_no": a.queue_no,
            "status": a.status,
        }
        for a, s, n in rows
    ]
