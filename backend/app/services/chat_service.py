"""问答编排：会话管理、检索、流式生成、引用与埋点（按学校隔离）。"""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import func, or_, select

from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import SessionFactory
from app.models import ChatMessage, ChatSession, Faq, School
from app.rag.prompt import FALLBACK_ANSWER, build_citations, build_messages
from app.rag.provider import get_provider
from app.rag.retriever import retrieve

logger = get_logger(__name__)


async def _school_meta(db, school_id: uuid.UUID | None) -> tuple[str, str]:
    if school_id is None:
        return "学校", ""
    school = (
        await db.execute(select(School).where(School.id == school_id))
    ).scalar_one_or_none()
    if school is None:
        return "学校", ""
    return school.name, school.hotline or school.phone


async def _ensure_session(
    db, session_id: uuid.UUID | None, *, school_id: uuid.UUID, campus_id: uuid.UUID | None,
    student_id: uuid.UUID | None, user_id: uuid.UUID | None, channel: str, question: str,
) -> ChatSession:
    if session_id:
        session = (
            await db.execute(
                select(ChatSession).where(
                    ChatSession.id == session_id, ChatSession.school_id == school_id
                )
            )
        ).scalar_one_or_none()
        if session:
            return session
    session = ChatSession(
        school_id=school_id, campus_id=campus_id, student_id=student_id, user_id=user_id,
        channel=channel, title=question[:40] or "新的对话",
    )
    db.add(session)
    await db.flush()
    return session


async def _faq_suggestions(
    db, school_id: uuid.UUID, campus_id: uuid.UUID | None, question: str, limit: int = 3
) -> list[dict]:
    stmt = select(Faq).where(Faq.school_id == school_id, Faq.is_active.is_(True))
    if campus_id:
        stmt = stmt.where(or_(Faq.campus_id == campus_id, Faq.campus_id.is_(None)))
    terms = [t for t in question.replace("？", " ").replace("?", " ").split() if len(t) >= 2]
    if terms:
        cond = []
        for t in terms[:4]:
            cond.append(Faq.question.ilike(f"%{t}%"))
            cond.append(Faq.keywords.ilike(f"%{t}%"))
        matched = (await db.execute(stmt.where(or_(*cond)).limit(limit))).scalars().all()
        if matched:
            return [{"id": str(f.id), "question": f.question, "answer": f.answer} for f in matched]
    hot = (
        await db.execute(stmt.order_by(Faq.is_hot.desc(), Faq.sort_order).limit(limit))
    ).scalars().all()
    return [{"id": str(f.id), "question": f.question, "answer": f.answer} for f in hot]


async def stream_answer(
    *,
    question: str,
    school_id: uuid.UUID,
    campus_id: uuid.UUID | None,
    session_id: uuid.UUID | None = None,
    student_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    channel: str = "h5",
    top_k: int | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """产出 SSE 事件：meta / delta / done。"""
    start = time.perf_counter()
    hits: list = []
    stats: dict = {}
    session_id_out = session_id

    async with SessionFactory() as db:
        session = await _ensure_session(
            db, session_id, school_id=school_id, campus_id=campus_id, student_id=student_id,
            user_id=user_id, channel=channel, question=question,
        )
        session_id_out = session.id
        history_rows = (
            await db.execute(
                select(ChatMessage)
                .where(ChatMessage.session_id == session.id)
                .order_by(ChatMessage.created_at.desc())
                .limit(6)
            )
        ).scalars().all()
        history = [
            {"role": m.role, "content": m.content}
            for m in reversed(history_rows)
            if m.role in ("user", "assistant")
        ]
        db.add(
            ChatMessage(session_id=session.id, role="user", content=question[:2000])
        )
        session.message_count = (session.message_count or 0) + 1
        await db.commit()

        school_name, hotline = await _school_meta(db, school_id)
        try:
            hits, stats = await retrieve(db, question, school_id, campus_id, top_k=top_k)
        except Exception as exc:
            logger.exception("检索失败: %s", exc)
            hits, stats = [], {"error": str(exc)}
        faqs = await _faq_suggestions(db, school_id, campus_id, question) if not hits else []

    citations = build_citations(hits)
    yield {
        "event": "meta",
        "session_id": str(session_id_out),
        "citations": citations,
        "stats": stats,
        "suggestions": faqs,
        "model": get_provider().name,
    }

    answer_parts: list[str] = []
    if not hits:
        fallback = FALLBACK_ANSWER.format(hotline=hotline or "学校总机")
        for i in range(0, len(fallback), 12):
            answer_parts.append(fallback[i : i + 12])
            yield {"event": "delta", "text": fallback[i : i + 12]}
    else:
        messages = build_messages(
            question, hits, school_name=school_name, hotline=hotline, history=history
        )
        stream_contexts = [
            {**cite, "content": hit.content} for cite, hit in zip(citations, hits, strict=False)
        ]
        try:
            async for piece in get_provider().chat_stream(messages, contexts=stream_contexts):
                answer_parts.append(piece)
                yield {"event": "delta", "text": piece}
        except Exception as exc:
            logger.exception("生成失败: %s", exc)
            tip = "\n\n（生成服务暂时不可用，请稍后重试或联系辅导员）"
            answer_parts.append(tip)
            yield {"event": "delta", "text": tip}

    total_latency = int((time.perf_counter() - start) * 1000)
    answer = "".join(answer_parts)
    is_fallback = not hits

    async with SessionFactory() as db:
        msg = ChatMessage(
            session_id=session_id_out,
            role="assistant",
            content=answer[:8000],
            citations=citations,
            latency_ms=total_latency,
            model=get_provider().name,
            is_fallback=is_fallback,
            tokens=len(answer),
        )
        db.add(msg)
        session = (
            await db.execute(select(ChatSession).where(ChatSession.id == session_id_out))
        ).scalar_one_or_none()
        if session:
            session.message_count = (session.message_count or 0) + 1
        await db.commit()
        message_id = str(msg.id)

    yield {
        "event": "done",
        "message_id": message_id,
        "session_id": str(session_id_out),
        "latency_ms": total_latency,
        "is_fallback": is_fallback,
    }


async def answer_once(
    *,
    question: str,
    school_id: uuid.UUID,
    campus_id: uuid.UUID | None,
    top_k: int | None = None,
) -> dict[str, Any]:
    """非流式（管理端测试台/评测用）。"""
    async with SessionFactory() as db:
        school_name, hotline = await _school_meta(db, school_id)
        hits, stats = await retrieve(db, question, school_id, campus_id, top_k=top_k)
        faqs = await _faq_suggestions(db, school_id, campus_id, question) if not hits else []

    if not hits:
        return {
            "answer": FALLBACK_ANSWER.format(hotline=hotline or "学校总机"),
            "citations": [], "stats": stats, "suggestions": faqs, "is_fallback": True,
        }
    messages = build_messages(question, hits, school_name=school_name, hotline=hotline)
    provider = get_provider()
    parts: list[str] = []
    citations_ = build_citations(hits)
    for_llm = [{**c, "content": h.content} for c, h in zip(citations_, hits, strict=False)]
    async for piece in provider.chat_stream(messages, contexts=for_llm):
        parts.append(piece)
    return {
        "answer": "".join(parts),
        "citations": build_citations(hits),
        "stats": stats,
        "suggestions": [],
        "is_fallback": False,
    }


async def chat_stats(db, school_id: uuid.UUID | None = None) -> dict:
    msg_stmt = select(func.count()).select_from(ChatMessage)
    if school_id is not None:
        msg_stmt = msg_stmt.join(ChatSession, ChatSession.id == ChatMessage.session_id).where(
            ChatSession.school_id == school_id
        )
    total = int((await db.execute(msg_stmt)).scalar_one())

    latency_stmt = select(func.avg(ChatMessage.latency_ms)).where(
        ChatMessage.role == "assistant"
    )
    if school_id is not None:
        latency_stmt = latency_stmt.join(
            ChatSession, ChatSession.id == ChatMessage.session_id
        ).where(ChatSession.school_id == school_id)
    avg_latency = (await db.execute(latency_stmt)).scalar_one() or 0

    def _feedback_stmt(value: int):
        stmt = select(func.count()).select_from(ChatMessage).where(ChatMessage.feedback == value)
        if school_id is not None:
            stmt = stmt.join(ChatSession, ChatSession.id == ChatMessage.session_id).where(
                ChatSession.school_id == school_id
            )
        return stmt

    up = int((await db.execute(_feedback_stmt(1))).scalar_one())
    down = int((await db.execute(_feedback_stmt(-1))).scalar_one())
    return {
        "total_queries": total,
        "avg_latency_ms": int(avg_latency),
        "feedback_up": up,
        "feedback_down": down,
        "provider": get_provider().name,
        "embedding_dim": settings.EMBEDDING_DIM,
        "vector_backend": settings.vector_backend,
    }
