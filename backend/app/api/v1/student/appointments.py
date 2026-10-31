"""学生端—环节预约与叫号。"""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_student
from app.core.timeutil import local_tz
from app.db.session import get_db
from app.models import Student
from app.services.appointment import book, list_slots, my_appointments

router = APIRouter(prefix="/appointments", tags=["学生端-预约"])


class BookRequest(BaseModel):
    node_id: uuid.UUID
    slot_start: datetime


@router.get("/slots", summary="可选时段")
async def slots(
    node_id: uuid.UUID = Query(...),
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    return await list_slots(db, student, node_id)


@router.get("", summary="我的预约")
async def mine(
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    return await my_appointments(db, student)


@router.post("", summary="预约环节办理")
async def create(
    payload: BookRequest,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    row = await book(db, student, payload.node_id, payload.slot_start)
    await db.commit()
    return {
        "id": str(row.id),
        "slot_label": row.slot_start.astimezone(local_tz()).strftime("%m-%d %H:%M"),
        "queue_no": row.queue_no,
        "status": row.status,
    }
