"""学生端—公告与常见问题（按学生所属学校隔离）。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.public import public_faqs, public_notice_detail, public_notices
from app.core.deps import get_current_student
from app.db.session import get_db
from app.models import Student

router = APIRouter(prefix="/notice", tags=["学生端-公告"])


@router.get("/list", summary="公告列表")
async def notices(
    limit: int = Query(20, ge=1, le=50),
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    return await public_notices(
        school_id=student.school_id, campus_id=student.campus_id, limit=limit, db=db
    )


@router.get("/{notice_id}", summary="公告详情")
async def notice_detail(
    request: Request,
    notice_id: uuid.UUID,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    return await public_notice_detail(
        request=request, notice_id=notice_id, school_id=student.school_id, db=db
    )


@router.get("/faqs/list", summary="常见问题")
async def faqs(
    limit: int = Query(30, ge=1, le=100),
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    return await public_faqs(
        school_id=student.school_id, campus_id=student.campus_id, limit=limit, db=db
    )
