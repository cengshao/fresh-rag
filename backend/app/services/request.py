"""通用申请单、接站与物资登记的业务编排。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db_locks import lock_row
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.models import (
    REQUEST_TYPES,
    ArrivalPlan,
    Student,
    StudentRequest,
    SupplyOrder,
    User,
)
from app.services.lookups import load_department_names
from app.services.message import send


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------- 申请单 ----------------


async def create_request(
    db: AsyncSession,
    student: Student,
    *,
    request_type: str,
    form_data: dict[str, Any],
    attachments: list[str] | None = None,
) -> StudentRequest:
    if request_type not in REQUEST_TYPES:
        raise ValidationError("不支持的申请类型")

    await lock_row(db, Student, student.id)
    exists = (
        await db.execute(
            select(StudentRequest).where(
                StudentRequest.student_id == student.id,
                StudentRequest.request_type == request_type,
                StudentRequest.status.in_(("pending", "approved")),
            )
        )
    ).scalars().first()
    if exists is not None:
        raise ConflictError(
            "你已提交过该申请" if exists.status == "pending" else "该申请已通过，无需重复提交"
        )

    row = StudentRequest(
        school_id=student.school_id, student_id=student.id, request_type=request_type,
        form_data=form_data, attachments=attachments or [], status="pending",
    )
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
    except IntegrityError:
        # 并发提交时唯一索引兜底，转成业务冲突而不是 500
        raise ConflictError("你已提交过该申请") from None
    return row


async def list_requests(
    db: AsyncSession, school_id: uuid.UUID, *, status: str = "", request_type: str = "",
    department_id: uuid.UUID | None = None, student_id: uuid.UUID | None = None,
    page: int = 1, size: int = 20,
) -> dict:
    stmt = (
        select(StudentRequest, Student)
        .join(Student, Student.id == StudentRequest.student_id)
        .where(StudentRequest.school_id == school_id)
    )
    if status:
        stmt = stmt.where(StudentRequest.status == status)
    if request_type:
        stmt = stmt.where(StudentRequest.request_type == request_type)
    if department_id:
        stmt = stmt.where(Student.department_id == department_id)
    if student_id:
        stmt = stmt.where(StudentRequest.student_id == student_id)

    total = int(
        (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    )
    rows = (
        await db.execute(
            stmt.order_by(StudentRequest.created_at.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
    ).all()

    dept_names = await load_department_names(db, (s.department_id for _, s in rows))

    return {
        "total": total,
        "items": [
            {
                "id": str(r.id),
                "request_type": r.request_type,
                "type_label": REQUEST_TYPES.get(r.request_type, r.request_type),
                "status": r.status,
                "form_data": r.form_data,
                "attachments": r.attachments,
                "review_comment": r.review_comment,
                "reviewer_name": r.reviewer_name,
                "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else "",
                "created_at": r.created_at.isoformat() if r.created_at else "",
                "student_id": str(s.id),
                "student_name": s.name,
                "student_no": s.student_no,
                "department_name": dept_names.get(s.department_id, "") if s.department_id else "",
                "class_name": s.class_name,
            }
            for r, s in rows
        ],
    }


async def review_request(
    db: AsyncSession, school_id: uuid.UUID, request_id: uuid.UUID,
    *, status: str, comment: str, reviewer: User,
    department_id: uuid.UUID | None = None,
) -> StudentRequest:
    if status not in ("approved", "rejected"):
        raise ValidationError("审核结果只能是 approved / rejected")
    row = await db.get(StudentRequest, request_id)
    if row is None or row.school_id != school_id:
        raise NotFoundError("申请单不存在")
    # 院系级角色只能审批本院系学生的申请
    if department_id is not None:
        student = await db.get(Student, row.student_id)
        if (
            student is None
            or student.deleted_at is not None
            or student.department_id != department_id
        ):
            raise NotFoundError("申请单不存在")
    if row.status != "pending":
        raise ConflictError("该申请已处理")

    row.status = status
    row.review_comment = comment
    row.reviewer_id = reviewer.id
    row.reviewer_name = reviewer.name or reviewer.username
    row.reviewed_at = _now()

    label = REQUEST_TYPES.get(row.request_type, "申请")
    await send(
        db, school_id=school_id,
        title=f"你的{label}已{'通过' if status == 'approved' else '被退回'}",
        body=comment or ("请按迎新流程继续办理。" if status == "approved" else "请补充材料后重新提交。"),
        audience="student", student_id=row.student_id, category="approval",
        link_type="flow", sender_name=row.reviewer_name, is_auto=True,
    )
    await db.flush()
    return row


# ---------------- 接站 ----------------


async def upsert_arrival(db: AsyncSession, student: Student, payload: dict) -> ArrivalPlan:
    await lock_row(db, Student, student.id)
    row = (
        await db.execute(select(ArrivalPlan).where(ArrivalPlan.student_id == student.id))
    ).scalars().first()
    if row is None:
        row = ArrivalPlan(school_id=student.school_id, student_id=student.id)
        db.add(row)

    arrive_at = payload.get("arrive_at")
    if arrive_at:
        try:
            row.arrive_at = datetime.fromisoformat(str(arrive_at).replace("Z", "+00:00"))
        except ValueError:
            raise ValidationError("到站时间格式不正确") from None
    row.transport_type = payload.get("transport_type", row.transport_type or "train")
    row.transport_no = payload.get("transport_no", row.transport_no or "")
    row.station = payload.get("station", row.station or "")
    row.companions = max(0, int(payload.get("companions") or 0))
    row.need_pickup = bool(payload.get("need_pickup"))
    row.note = payload.get("note", "")[:200]
    await db.flush()
    return row


async def list_arrivals(
    db: AsyncSession,
    school_id: uuid.UUID,
    *,
    need_pickup: bool | None = None,
    department_id: uuid.UUID | None = None,
) -> dict:
    stmt = (
        select(ArrivalPlan, Student)
        .join(Student, Student.id == ArrivalPlan.student_id)
        .where(ArrivalPlan.school_id == school_id)
    )
    if need_pickup:
        stmt = stmt.where(ArrivalPlan.need_pickup.is_(True))
    # 接站名单含手机号，院系管理员只能看本院系
    if department_id:
        stmt = stmt.where(Student.department_id == department_id)
    rows = (await db.execute(stmt.order_by(ArrivalPlan.arrive_at))).all()

    return {
        "total": len(rows),
        "pickup_count": sum(1 for a, _ in rows if a.need_pickup),
        "companions": sum(a.companions for a, _ in rows),
        "items": [
            {
                "id": str(a.id),
                "student_name": s.name,
                "student_no": s.student_no,
                "phone": s.phone,
                "arrive_at": a.arrive_at.isoformat() if a.arrive_at else "",
                "transport_type": a.transport_type,
                "transport_no": a.transport_no,
                "station": a.station,
                "companions": a.companions,
                "need_pickup": a.need_pickup,
                "note": a.note,
            }
            for a, s in rows
        ],
    }


# ---------------- 物资 ----------------


async def upsert_supply(
    db: AsyncSession, student: Student, *, item_type: str, size: str, qty: int
) -> SupplyOrder:
    await lock_row(db, Student, student.id)
    row = (
        await db.execute(
            select(SupplyOrder).where(
                SupplyOrder.student_id == student.id, SupplyOrder.item_type == item_type
            )
        )
    ).scalars().first()
    if row is None:
        row = SupplyOrder(school_id=student.school_id, student_id=student.id, item_type=item_type)
        db.add(row)
    row.size = size[:10]
    row.qty = max(1, min(qty, 9))
    await db.flush()
    return row


async def supply_stats(
    db: AsyncSession, school_id: uuid.UUID, *, department_id: uuid.UUID | None = None
) -> dict:
    stmt = (
        select(SupplyOrder, Student)
        .join(Student, Student.id == SupplyOrder.student_id)
        .where(SupplyOrder.school_id == school_id)
    )
    if department_id:
        stmt = stmt.where(Student.department_id == department_id)
    rows = (await db.execute(stmt)).all()

    sizes: dict[str, int] = {}
    by_dept: dict[str, dict[str, int]] = {}
    for order, student in rows:
        sizes[order.size or "未填"] = sizes.get(order.size or "未填", 0) + order.qty
        key = str(student.department_id or "unassigned")
        by_dept.setdefault(key, {})
        by_dept[key][order.size or "未填"] = by_dept[key].get(order.size or "未填", 0) + order.qty

    dept_ids = [uuid.UUID(k) for k in by_dept if k != "unassigned"]
    names = {
        str(dept_id): name
        for dept_id, name in (
            await load_department_names(db, dept_ids)
        ).items()
    }

    return {
        "total_orders": len(rows),
        "total_items": sum(o.qty for o, _ in rows),
        "by_size": sizes,
        "by_department": [
            {"department": names.get(k, "未分配院系"), "sizes": v,
             "total": sum(v.values())}
            for k, v in by_dept.items()
        ],
        "orders": [
            {
                "id": str(o.id),
                "student_name": s.name,
                "student_no": s.student_no,
                "size": o.size,
                "qty": o.qty,
                "status": o.status,
            }
            for o, s in rows
        ],
    }
