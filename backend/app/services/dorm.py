"""床位分配：自选锁位、确认入住、管理员批量分配与锁回收。

并发策略：用条件更新 `UPDATE ... WHERE status='free'` 判断影响行数，
数据库层面天然互斥，不需要悲观锁或分布式锁。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db_locks import lock_row
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.models import DormBed, DormBuilding, DormRoom, Student
from app.services.flow_service import node_unlock_state

LOCK_MINUTES = 15


def _now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    """SQLite 读回的 DateTime 可能不带 tzinfo，统一按 UTC 处理。"""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


async def release_expired(db: AsyncSession) -> int:
    """worker 调用：回收超时未确认的锁。"""
    res = await db.execute(
        update(DormBed)
        .where(DormBed.status == "locked", DormBed.locked_until < _now())
        .values(status="free", locked_by=None, locked_until=None)
    )
    return int(res.rowcount or 0)


async def _bed_scope(db: AsyncSession, bed_id: uuid.UUID, school_id: uuid.UUID) -> tuple[DormBed, DormRoom]:
    bed = await db.get(DormBed, bed_id)
    if bed is None or bed.school_id != school_id:
        raise NotFoundError("床位不存在")
    room = await db.get(DormRoom, bed.room_id)
    if room is None:
        raise NotFoundError("房间不存在")
    return bed, room


async def options(db: AsyncSession, student: Student) -> dict:
    """可选的楼栋/房间/床位。按性别与当前占用过滤。"""
    unlocked, reason = await node_unlock_state(db, student)
    if not unlocked:
        # 前置环节没做完就展示床表，等于绕开流程，直接返回未解锁状态
        return {"buildings": [], "my_bed": None, "locked": True, "lock_reason": reason}

    buildings = (
        await db.execute(
            select(DormBuilding)
            .where(DormBuilding.campus_id == student.campus_id)
            .order_by(DormBuilding.sort_order)
        )
    ).scalars().all()

    allowed = [b for b in buildings if b.gender in ("不限", "", student.gender)]
    allowed_ids = [b.id for b in allowed]
    if not allowed_ids:
        return {"buildings": [], "my_bed": None, "locked": False, "lock_reason": ""}

    rooms = (
        await db.execute(
            select(DormRoom)
            .where(DormRoom.building_id.in_(allowed_ids))
            .order_by(DormRoom.building_id, DormRoom.floor, DormRoom.room_no)
        )
    ).scalars().all()
    room_ids = [r.id for r in rooms]

    beds = (
        await db.execute(
            select(DormBed).where(DormBed.room_id.in_(room_ids)).order_by(DormBed.room_id, DormBed.bed_no)
        )
    ).scalars().all() if room_ids else []

    occupied = {b.student_id for b in beds if b.student_id}
    mine = next((b for b in beds if b.student_id == student.id), None)

    by_room: dict[uuid.UUID, list[dict]] = {}
    for bed in beds:
        free = bed.status == "free" and bed.student_id is None
        by_room.setdefault(bed.room_id, []).append(
            {
                "id": str(bed.id),
                "bed_no": bed.bed_no,
                "status": bed.status if not free else "free",
                "selectable": free and mine is None,
                "is_mine": bed.student_id == student.id,
            }
        )

    result = []
    for building in allowed:
        b_rooms: list[dict] = []
        free_total = 0
        for room in rooms:
            if room.building_id != building.id:
                continue
            free_count = sum(1 for bed in by_room.get(room.id, []) if bed["status"] == "free")
            free_total += free_count
            b_rooms.append(
                {
                    "id": str(room.id),
                    "room_no": room.room_no,
                    "floor": room.floor,
                    "room_type": room.room_type,
                    "capacity": room.capacity,
                    "free_count": free_count,
                    "beds": by_room.get(room.id, []),
                }
            )
        result.append(
            {
                "id": str(building.id),
                "name": building.name,
                "gender": building.gender,
                "rooms": b_rooms,
                "free_count": free_total,
            }
        )

    return {
        "buildings": result,
        "my_bed": (
            {
                "bed_id": str(mine.id),
                "building_name": next((b.name for b in allowed if b.id == next(
                    (r.building_id for r in rooms if r.id == mine.room_id), None
                )), ""),
                "room_no": next((r.room_no for r in rooms if r.id == mine.room_id), ""),
                "bed_no": mine.bed_no,
            }
            if mine
            else None
        ),
        "occupied_count": len(occupied),
        "locked": False,
        "lock_reason": "",
    }


async def lock_bed(db: AsyncSession, student: Student, bed_id: uuid.UUID) -> dict:
    unlocked, reason = await node_unlock_state(db, student)
    if not unlocked:
        raise ValidationError(reason)
    await lock_row(db, Student, student.id)
    bed, room = await _bed_scope(db, bed_id, student.school_id)
    if room.gender not in ("不限", "", student.gender):
        raise ValidationError("该房间与你的性别不符")

    has_bed = (
        await db.execute(
            select(DormBed).where(
                DormBed.student_id == student.id, DormBed.school_id == student.school_id
            )
        )
    ).scalars().first()
    if has_bed is not None:
        raise ConflictError("你已分配床位，如需调整请联系辅导员")

    # 同一学生只保留一个锁位：换床时先释放自己之前的锁，避免锁满整层
    await db.execute(
        update(DormBed)
        .where(
            DormBed.school_id == student.school_id,
            DormBed.locked_by == student.id,
            DormBed.status == "locked",
        )
        .values(status="free", locked_by=None, locked_until=None)
    )

    res = await db.execute(
        update(DormBed)
        .where(DormBed.id == bed_id, DormBed.status == "free")
        .values(
            status="locked",
            locked_by=student.id,
            locked_until=_now() + timedelta(minutes=LOCK_MINUTES),
        )
    )
    if not (res.rowcount or 0):
        raise ConflictError("该床位刚被他人选中，请换一个床位")

    await db.commit()
    return {
        "bed_id": str(bed_id),
        "room_no": room.room_no,
        "bed_no": bed.bed_no,
        "expires_in": LOCK_MINUTES * 60,
    }


def _lock_expired(value: datetime | None) -> bool:
    if value is None:
        return True
    locked_until = _as_utc(value)
    return locked_until <= _now()


async def confirm_bed(db: AsyncSession, student: Student, bed_id: uuid.UUID) -> dict:
    unlocked, reason = await node_unlock_state(db, student)
    if not unlocked:
        raise ValidationError(reason)
    await lock_row(db, Student, student.id)
    bed, room = await _bed_scope(db, bed_id, student.school_id)
    if bed.locked_by != student.id or bed.status != "locked":
        raise ValidationError("锁位已过期，请重新选择床位")
    if _lock_expired(bed.locked_until):
        # worker 回收有延迟：锁已过期时不能凭旧锁确认，释放后要求重新选
        bed.status = "free"
        bed.locked_by = None
        bed.locked_until = None
        await db.commit()
        raise ValidationError("锁位已过期，请重新选择床位")

    bed.status = "occupied"
    bed.student_id = student.id
    bed.locked_by = None
    bed.locked_until = None

    student.dorm_building_id = room.building_id
    student.room_no = room.room_no
    student.bed_no = bed.bed_no
    await db.commit()

    return {
        "room_no": room.room_no,
        "bed_no": bed.bed_no,
        "building_id": str(room.building_id),
    }


async def admin_overview(db: AsyncSession, school_id: uuid.UUID) -> dict:
    rooms = (
        await db.execute(
            select(DormRoom, DormBuilding)
            .join(DormBuilding, DormBuilding.id == DormRoom.building_id)
            .where(DormRoom.school_id == school_id)
            .order_by(DormBuilding.sort_order, DormRoom.room_no)
        )
    ).all()
    beds = (
        await db.execute(select(DormBed).where(DormBed.school_id == school_id))
    ).scalars().all()

    by_room: dict[uuid.UUID, list[DormBed]] = {}
    for bed in beds:
        by_room.setdefault(bed.room_id, []).append(bed)

    student_ids = {b.student_id for b in beds if b.student_id}
    names: dict[uuid.UUID, str] = {}
    if student_ids:
        rows = (
            await db.execute(select(Student).where(Student.id.in_(student_ids)))
        ).scalars().all()
        names = {s.id: s.name for s in rows}

    items = []
    for room, building in rooms:
        room_beds = sorted(by_room.get(room.id, []), key=lambda b: b.bed_no)
        items.append(
            {
                "room_id": str(room.id),
                "building_name": building.name,
                "room_no": room.room_no,
                "floor": room.floor,
                "room_type": room.room_type,
                "capacity": room.capacity,
                "occupied": sum(1 for b in room_beds if b.status == "occupied"),
                "locked": sum(1 for b in room_beds if b.status == "locked"),
                "beds": [
                    {
                        "id": str(b.id),
                        "bed_no": b.bed_no,
                        "status": b.status,
                        "student_name": names.get(b.student_id, "") if b.student_id else "",
                    }
                    for b in room_beds
                ],
            }
        )
    return {
        "rooms": items,
        "total_beds": len(beds),
        "occupied": sum(1 for b in beds if b.status == "occupied"),
        "free": sum(1 for b in beds if b.status == "free"),
        "locked": sum(1 for b in beds if b.status == "locked"),
    }


async def assign(db: AsyncSession, school_id: uuid.UUID, student_id: uuid.UUID, bed_id: uuid.UUID) -> dict:
    student = await db.get(Student, student_id)
    if student is None or student.school_id != school_id:
        raise NotFoundError("新生不存在")
    await lock_row(db, Student, student_id)
    bed, room = await _bed_scope(db, bed_id, school_id)
    if bed.status == "occupied" and bed.student_id != student_id:
        raise ConflictError("该床位已被占用")

    # 释放该生原有床位
    old = (
        await db.execute(
            select(DormBed).where(
                DormBed.student_id == student_id, DormBed.school_id == school_id
            )
        )
    ).scalars().first()
    if old is not None and old.id != bed_id:
        old.status = "free"
        old.student_id = None

    bed.status = "occupied"
    bed.student_id = student_id
    bed.locked_by = None
    bed.locked_until = None
    student.dorm_building_id = room.building_id
    student.room_no = room.room_no
    student.bed_no = bed.bed_no
    await db.commit()
    return {"student_name": student.name, "room_no": room.room_no, "bed_no": bed.bed_no}


async def release(db: AsyncSession, school_id: uuid.UUID, bed_id: uuid.UUID) -> dict:
    bed, _ = await _bed_scope(db, bed_id, school_id)
    if bed.student_id:
        student = await db.get(Student, bed.student_id)
        if student is not None:
            student.dorm_building_id = None
            student.room_no = ""
            student.bed_no = ""
    bed.status = "free"
    bed.student_id = None
    bed.locked_by = None
    bed.locked_until = None
    await db.commit()
    return {"bed_id": str(bed_id), "status": "free"}


async def seed_rooms(
    db: AsyncSession,
    school_id: uuid.UUID,
    campus_id: uuid.UUID,
    *,
    building_id: uuid.UUID | None = None,
    rooms_per_floor: int = 6,
    beds_per_room: int = 4,
) -> int:
    """按宿舍楼生成房间与床位（默认每层 6 间、每间 4 床）。

    幂等：已有房间的楼栋整体跳过，可重复调用；
    `building_id` / `rooms_per_floor` / `beds_per_room` 供数据包按校情定制。
    """
    stmt = select(DormBuilding).where(DormBuilding.campus_id == campus_id)
    if building_id is not None:
        stmt = stmt.where(DormBuilding.id == building_id)
    buildings = (await db.execute(stmt)).scalars().all()
    existing = set(
        (
            await db.execute(
                select(DormRoom.building_id).where(DormRoom.campus_id == campus_id).distinct()
            )
        ).scalars().all()
    )
    created = 0
    for building in buildings:
        if building.id in existing:  # 幂等：已有房间的楼栋跳过
            continue
        floors = max(1, min(building.floors or 6, 30))
        per_floor = max(1, min(rooms_per_floor, 50))
        beds_count = max(1, min(beds_per_room, 8))
        for floor in range(1, floors + 1):
            for idx in range(1, per_floor + 1):
                room = DormRoom(
                    school_id=school_id, campus_id=campus_id, building_id=building.id,
                    floor=floor, room_no=f"{floor}{idx:02d}", gender=building.gender,
                    capacity=beds_count,
                    room_type="四人间" if beds_count == 4 else f"{beds_count}人间",
                    sort_order=floor * 100 + idx,
                )
                db.add(room)
                await db.flush()
                for bed_no in range(1, beds_count + 1):
                    db.add(
                        DormBed(
                            school_id=school_id, room_id=room.id, bed_no=f"{bed_no}", status="free",
                        )
                    )
                    created += 1
    await db.commit()
    return created
