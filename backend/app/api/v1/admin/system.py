"""管理端—系统配置、审计日志与仪表盘。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import require_perms
from app.core.exceptions import NotFoundError
from app.core.pagination import Page, PageParams
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import (
    AuditLog,
    ChatMessage,
    ChatSession,
    FlowTemplate,
    KbDocument,
    MapPoint,
    Material,
    Notice,
    Student,
    User,
)
from app.schemas.common import Message
from app.schemas.user import AuditLogOut
from app.services.chat_service import chat_stats

router = APIRouter(prefix="/system", tags=["管理端-系统设置"])


class ConfigItem(BaseModel):
    key: str
    value: str
    description: str = ""


@router.get("/dashboard", summary="仪表盘数据")
async def dashboard(
    campus_id: uuid.UUID | None = Query(None),
    _: User = Depends(require_perms("student:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
) -> dict:
    campus_id = tenant.require_campus(campus_id)
    sid = tenant.school_id

    student_stmt = select(Student).where(Student.school_id == sid)
    if campus_id:
        student_stmt = student_stmt.where(Student.campus_id == campus_id)
    students = (await db.execute(student_stmt)).scalars().all()

    pending_stmt = (
        select(func.count())
        .select_from(Material)
        .join(Student, Student.id == Material.student_id)
        .where(Material.status == "pending", Student.school_id == sid)
    )
    pending_materials = int((await db.execute(pending_stmt)).scalar_one())
    doc_count = int(
        (
            await db.execute(
                select(func.count()).select_from(KbDocument).where(KbDocument.school_id == sid)
            )
        ).scalar_one()
    )
    point_stmt = select(func.count()).select_from(MapPoint).where(MapPoint.school_id == sid)
    if campus_id:
        point_stmt = point_stmt.where(MapPoint.campus_id == campus_id)
    point_count = int((await db.execute(point_stmt)).scalar_one())
    notice_count = int(
        (
            await db.execute(
                select(func.count()).select_from(Notice).where(Notice.school_id == sid)
            )
        ).scalar_one()
    )
    active_flow = (
        await db.execute(
            select(FlowTemplate).where(
                FlowTemplate.school_id == sid, FlowTemplate.is_active.is_(True)
            )
        )
    ).scalars().first()

    trend: dict[str, int] = {}
    today = datetime.now(UTC).date()
    for i in range(6, -1, -1):
        trend[(today - timedelta(days=i)).strftime("%m-%d")] = 0
    for s in students:
        if s.checkin_at:
            key = s.checkin_at.strftime("%m-%d")
            if key in trend:
                trend[key] += 1

    recent = (
        await db.execute(
            select(AuditLog)
            .where(AuditLog.school_id == sid)
            .order_by(AuditLog.created_at.desc())
            .limit(8)
        )
    ).scalars().all()
    chat = await chat_stats(db, sid)

    return {
        "student": {
            "total": len(students),
            "checked_in": sum(1 for s in students if s.checkin_status == "checked_in"),
            "in_progress": sum(1 for s in students if s.checkin_status == "in_progress"),
            "not_started": sum(1 for s in students if s.checkin_status == "not_started"),
            "avg_percent": int(sum(s.progress_percent for s in students) / len(students)) if students else 0,
        },
        "pending_materials": pending_materials,
        "knowledge": {"documents": doc_count, "chunks": chat.get("total_queries", 0)},
        "map": {"points": point_count},
        "notice_count": notice_count,
        "active_flow": {
            "id": str(active_flow.id) if active_flow else None,
            "name": active_flow.name if active_flow else "",
            "version": active_flow.version if active_flow else 0,
            "nodes": len(active_flow.nodes) if active_flow else 0,
        },
        "chat": chat,
        "trend": [{"date": k, "count": v} for k, v in trend.items()],
        "recent_audit": [
            {
                "id": str(a.id), "username": a.username, "action": a.action,
                "module": a.module, "target": a.target,
                "created_at": a.created_at.isoformat() if a.created_at else "",
            }
            for a in recent
        ],
        "system": {
            "vector_backend": settings.vector_backend,
            "llm_provider": chat.get("provider", ""),
            "env": settings.ENV,
            "version": settings.APP_VERSION,
        },
    }


@router.get("/audit-logs", response_model=Page[AuditLogOut], summary="审计日志")
async def audit_logs(
    module: str | None = Query(None),
    action: str | None = Query(None),
    username: str | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    _: User = Depends(require_perms("audit:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AuditLog).where(AuditLog.school_id == tenant.school_id)
    if module:
        stmt = stmt.where(AuditLog.module == module)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if username:
        stmt = stmt.where(AuditLog.username.ilike(f"%{username}%"))
    total = int((await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one())
    rows = (
        await db.execute(
            stmt.order_by(AuditLog.created_at.desc()).offset((page - 1) * size).limit(size)
        )
    ).scalars().all()
    return Page.build(list(rows), total, PageParams(page=page, size=size))


@router.get("/info", summary="系统运行信息")
async def system_info(_: User = Depends(require_perms("system:read"))) -> dict:
    return {
        "app_name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "env": settings.ENV,
        "vector_backend": settings.vector_backend,
        "embedding_dim": settings.EMBEDDING_DIM,
        "llm_provider": settings.LLM_PROVIDER,
        "chat_model": settings.CHAT_MODEL,
        "rerank_enabled": settings.RERANK_ENABLED,
        "score_threshold": settings.SCORE_THRESHOLD,
        "chunk_size": settings.CHUNK_SIZE,
        "chunk_overlap": settings.CHUNK_OVERLAP,
        "rate_limit": settings.RATE_LIMIT_PER_MINUTE,
        "chat_rate_limit": settings.CHAT_RATE_LIMIT_PER_MINUTE,
        "upload_max_mb": settings.MAX_UPLOAD_MB,
    }


@router.get("/chat-messages", summary="问答会话记录")
async def chat_messages(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    _: User = Depends(require_perms("knowledge:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(ChatMessage)
        .join(ChatSession, ChatSession.id == ChatMessage.session_id)
        .where(ChatMessage.role == "assistant", ChatSession.school_id == tenant.school_id)
    )
    total = int((await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one())
    rows = (
        await db.execute(
            stmt.order_by(ChatMessage.created_at.desc()).offset((page - 1) * size).limit(size)
        )
    ).scalars().all()
    return Page.build(
        [
            {
                "id": str(m.id), "content": m.content[:300],
                "citations": m.citations, "latency_ms": m.latency_ms,
                "feedback": m.feedback, "is_fallback": m.is_fallback,
                "model": m.model,
                "created_at": m.created_at.isoformat() if m.created_at else "",
            }
            for m in rows
        ],
        total,
        PageParams(page=page, size=size),
    )


@router.post("/chat-messages/{message_id}/feedback", response_model=Message, summary="标记问答质量")
async def mark_feedback(
    message_id: uuid.UUID,
    feedback: int = Query(ge=-1, le=1),
    _: User = Depends(require_perms("knowledge:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(ChatMessage)
        .join(ChatSession, ChatSession.id == ChatMessage.session_id)
        .where(ChatMessage.id == message_id)
    )
    if tenant.school_id is not None:
        stmt = stmt.where(ChatSession.school_id == tenant.school_id)
    msg = (await db.execute(stmt)).scalar_one_or_none()
    if msg is None:
        raise NotFoundError("问答记录不存在")
    msg.feedback = feedback
    await db.commit()
    return Message(message="已记录反馈")
