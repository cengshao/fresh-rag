"""学生端—宿舍床位自选。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_student
from app.db.session import get_db
from app.models import Student
from app.services.dorm import confirm_bed, lock_bed, options

router = APIRouter(prefix="/dorm", tags=["学生端-宿舍"])


@router.get("/options", summary="可选楼栋与床位")
async def dorm_options(
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    return await options(db, student)


@router.post("/beds/{bed_id}/lock", summary="锁定床位（15 分钟）")
async def lock(
    bed_id: uuid.UUID,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    return await lock_bed(db, student, bed_id)


@router.post("/beds/{bed_id}/confirm", summary="确认入住")
async def confirm(
    bed_id: uuid.UUID,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    return await confirm_bed(db, student, bed_id)
