"""学生端—个人中心。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_student
from app.db.session import get_db
from app.models import Material, Student
from app.schemas.student import MaterialOut, ProfileUpdate
from app.services.audit import log_action

router = APIRouter(prefix="/profile", tags=["学生端-个人中心"])


@router.get("", summary="我的资料")
async def my_profile(
    student: Student = Depends(get_current_student), db: AsyncSession = Depends(get_db)
):
    materials = (
        await db.execute(
            select(Material).where(Material.student_id == student.id).order_by(Material.created_at)
        )
    ).scalars().all()
    return {
        "id": str(student.id),
        "student_no": student.student_no,
        "name": student.name,
        "gender": student.gender,
        "id_card_mask": student.id_card_mask,
        "phone": student.phone,
        "email": student.email,
        "class_name": student.class_name,
        "college": student.department.name if student.department else "",
        "major": student.major.name if student.major else "",
        "dorm": student.dorm.name if student.dorm else "",
        "room_no": student.room_no,
        "bed_no": student.bed_no,
        "hometown": student.hometown,
        "emergency_contact": student.emergency_contact,
        "emergency_phone": student.emergency_phone,
        "arrival_method": student.arrival_method,
        "arrival_time": student.arrival_time,
        "checkin_status": student.checkin_status,
        "progress_percent": student.progress_percent,
        "materials": [MaterialOut.model_validate(m).model_dump() for m in materials],
    }


@router.put("", summary="更新联系方式")
async def update_profile(
    payload: ProfileUpdate,
    request: Request,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    db_student = (
        await db.execute(select(Student).where(Student.id == student.id))
    ).scalar_one()
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(db_student, k, v)
    await log_action(
        db, action="update", module="student_profile", target=db_student.student_no,
        detail={"fields": list(payload.model_dump(exclude_unset=True).keys())},
        student=db_student, request=request,
    )
    await db.commit()
    return {"success": True, "message": "资料已更新"}
