"""管理端—消息群发。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_perms
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import Message, User
from app.services.audit import log_action
from app.services.message import push_reminder, send

router = APIRouter(prefix="/messages", tags=["管理端-消息"])


class SendRequest(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    body: str = ""
    audience: str = Field(default="all", pattern="^(all|dept|student)$")
    department_id: uuid.UUID | None = None
    student_id: uuid.UUID | None = None
    category: str = Field(default="notice", pattern="^(notice|todo|approval|system)$")
    link_type: str = ""
    link_id: str = ""


@router.get("", summary="已发送消息")
async def sent(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=50),
    _: User = Depends(require_perms("notice:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    base = select(Message).where(Message.school_id == tenant.school_id)
    total = int(
        (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    )
    rows = (
        await db.execute(
            base.order_by(Message.created_at.desc()).offset((page - 1) * size).limit(size)
        )
    ).scalars().all()
    return {
        "total": total,
        "items": [
            {
                "id": str(m.id),
                "title": m.title,
                "category": m.category,
                "audience": m.audience,
                "is_auto": m.is_auto,
                "sender_name": m.sender_name,
                "created_at": m.created_at.isoformat() if m.created_at else "",
            }
            for m in rows
        ],
    }


@router.post("", summary="发送消息")
async def create(
    payload: SendRequest,
    request: Request,
    user: User = Depends(require_perms("notice:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    msg = await send(
        db,
        school_id=tenant.school_id,
        title=payload.title,
        body=payload.body,
        audience=payload.audience,
        department_id=payload.department_id,
        student_id=payload.student_id,
        category=payload.category,
        link_type=payload.link_type,
        link_id=payload.link_id,
        sender_name=user.name or user.username,
    )
    await log_action(
        db, action="send_message", module="message", target=payload.title[:40],
        detail={"audience": payload.audience}, user=user, request=request,
        school_id=tenant.school_id,
    )
    await db.commit()
    return {"id": str(msg.id), "message": "已发送"}


@router.post("/remind", summary="一键催办未开始的新生")
async def remind(
    user: User = Depends(require_perms("notice:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    count = await push_reminder(db, tenant.school_id)
    await db.commit()
    return {"sent": count, "message": f"已向 {count} 名新生推送提醒" if count else "今天已提醒过或没有需要提醒的新生"}
