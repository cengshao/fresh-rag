"""学生端—消息中心。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_student
from app.db.session import get_db
from app.models import Student
from app.services.message import list_for_student, mark_read, unread_count

router = APIRouter(prefix="/messages", tags=["学生端-消息"])


@router.get("", summary="消息列表")
async def messages(
    category: str = Query(""),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=50),
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    return await list_for_student(db, student, category=category, page=page, size=size)


@router.get("/unread", summary="未读数")
async def unread(
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    return {"count": await unread_count(db, student)}


@router.post("/{message_id}/read", summary="标记已读")
async def read(
    message_id: uuid.UUID,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    data = await mark_read(db, student, message_id)
    await db.commit()
    return data
