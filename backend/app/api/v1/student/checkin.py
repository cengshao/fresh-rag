"""学生端—电子报到单。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_student
from app.db.session import get_db
from app.models import Student
from app.services.checkin import _pending_nodes, issue_checkin_card

router = APIRouter(prefix="/checkin", tags=["学生端-报到单"])


@router.get("/qr", summary="获取电子报到单（60 秒有效）")
async def checkin_qr(
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
) -> dict:
    card = issue_checkin_card(student)
    card["nodes"] = await _pending_nodes(db, student)
    card["checkin_status"] = student.checkin_status
    card["progress_percent"] = student.progress_percent
    card["dorm_name"] = student.dorm.name if student.dorm else ""
    card["room_no"] = student.room_no
    card["bed_no"] = student.bed_no
    card["department_name"] = student.department.name if student.department else ""
    card["class_name"] = student.class_name
    return card
