"""学生端—申请单、接站登记与物资登记。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_student
from app.db.session import get_db
from app.models import ArrivalPlan, Student, StudentRequest, SupplyOrder
from app.services.request import (
    create_request,
    list_requests,
    upsert_arrival,
    upsert_supply,
)

router = APIRouter(prefix="/requests", tags=["学生端-申请"])


class RequestCreate(BaseModel):
    request_type: str = "green_channel"
    form_data: dict[str, Any] = Field(default_factory=dict)
    attachments: list[str] = Field(default_factory=list)


class ArrivalIn(BaseModel):
    arrive_at: str = ""
    transport_type: str = "train"
    transport_no: str = ""
    station: str = ""
    companions: int = 0
    need_pickup: bool = False
    note: str = ""


class SupplyIn(BaseModel):
    item_type: str = "uniform"
    size: str = ""
    qty: int = 1


@router.get("", summary="我的申请")
async def my_requests(
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    data = await list_requests(db, student.school_id, student_id=student.id, size=50)
    return data


@router.post("", summary="提交申请")
async def submit_request(
    payload: RequestCreate,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    row = await create_request(
        db, student, request_type=payload.request_type,
        form_data=payload.form_data, attachments=payload.attachments,
    )
    await db.commit()
    return {"id": str(row.id), "status": row.status}


@router.get("/arrival", summary="我的行程")
async def my_arrival(
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    row = (
        await db.execute(select(ArrivalPlan).where(ArrivalPlan.student_id == student.id))
    ).scalar_one_or_none()
    if row is None:
        return {}
    return {
        "arrive_at": row.arrive_at.isoformat() if row.arrive_at else "",
        "transport_type": row.transport_type,
        "transport_no": row.transport_no,
        "station": row.station,
        "companions": row.companions,
        "need_pickup": row.need_pickup,
        "note": row.note,
    }


@router.post("/arrival", summary="登记到站信息")
async def save_arrival(
    payload: ArrivalIn,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    row = await upsert_arrival(db, student, payload.model_dump())
    await db.commit()
    return {"id": str(row.id), "need_pickup": row.need_pickup}


@router.get("/supply", summary="我的物资登记")
async def my_supply(
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(select(SupplyOrder).where(SupplyOrder.student_id == student.id))
    ).scalars().all()
    return [
        {"item_type": r.item_type, "size": r.size, "qty": r.qty, "status": r.status}
        for r in rows
    ]


@router.post("/supply", summary="登记军训服装尺码")
async def save_supply(
    payload: SupplyIn,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    row = await upsert_supply(
        db, student, item_type=payload.item_type, size=payload.size, qty=payload.qty
    )
    await db.commit()
    return {"item_type": row.item_type, "size": row.size, "qty": row.qty}


@router.get("/unread-hint", summary="未处理申请数（首页角标用）")
async def unread_hint(
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(StudentRequest).where(
                StudentRequest.student_id == student.id,
                StudentRequest.status == "pending",
            )
        )
    ).scalars().all()
    return {"pending": len(rows)}
