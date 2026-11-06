"""问答编排：会话管理、检索、流式生成、引用与埋点（按学校隔离）。"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import case, func, or_, select, update

from app.core.config import settings
from app.core.exceptions import NotFoundError
from app.core.logging import get_logger
from app.db.session import SessionFactory
from app.models import ChatMessage, ChatSession, Faq, School
from app.rag.prompt import FALLBACK_ANSWER, build_citations, build_messages
from app.rag.provider import degraded_info, get_provider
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
            # 会话必须属于当前提问人：否则可以把别人的历史消息带进本次 prompt
            owner_ok = True
            if student_id is not None:
                owner_ok = session.student_id == student_id
            if user_id is not None:
                owner_ok = owner_ok and session.user_id == user_id
            if student_id is None and user_id is None:
                owner_ok = session.student_id is None and session.user_id is None
            if owner_ok:
                return session
            raise NotFoundError("会话不存在或已失效，请新建对话")
    session = ChatSession(
        school_id=school_id, campus_id=campus_id, student_id=student_id, user_id=user_id,
        channel=channel, title=question[:40] or "新的对话",
    )
    db.add(session)
    await db.flush()
    return session


async def ensure_session_owner(
    db, session_id: uuid.UUID | None, *, student_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> None:
    """在建立流式响应前先校验会话归属，避免把别人的历史带进 prompt。"""
    if session_id is None:
        return
    session = await db.get(ChatSession, session_id)
    if session is None:
        raise NotFoundError("会话不存在")
    if student_id is not None and session.student_id != student_id:
        raise NotFoundError("会话不存在")
    if user_id is not None and session.user_id != user_id:
        raise NotFoundError("会话不存在")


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


# 生成任务必须持强引用，否则可能被 GC —— 回答丢失且日志里没有任何异常
_ANSWER_TASKS: set[asyncio.Task] = set()
ANSWER_QUEUE_SIZE = 256


def _emit(queue: asyncio.Queue, event: dict[str, Any] | None) -> None:
    """非阻塞投递。消费方断开后队列会塞满，此时丢帧即可，answer_parts 仍在累积。"""
    try:
        queue.put_nowait(event)
    except asyncio.QueueFull:
        pass


async def _persist_answer(
    *,
    session_id: uuid.UUID,
    answer: str,
    citations: list,
    actions: list,
    latency_ms: int,
    is_fallback: bool,
) -> str:
    """回答落库。独立 session、独立事务，保证请求被取消后仍能执行。"""
    async with SessionFactory() as db:
        await db.execute(
            update(ChatSession)
            .where(ChatSession.id == session_id)
            .values(message_count=func.coalesce(ChatSession.message_count, 0) + 1)
        )
        msg = ChatMessage(
            session_id=session_id,
            role="assistant",
            content=answer[:8000],
            citations=citations,
            latency_ms=latency_ms,
            model=get_provider().name,
            is_fallback=is_fallback,
            actions=actions,
            tokens=len(answer),
        )
        db.add(msg)
        await db.commit()
        return str(msg.id)


async def _answer_worker(
    queue: asyncio.Queue,
    *,
    question: str,
    school_id: uuid.UUID,
    campus_id: uuid.UUID | None,
    session_id: uuid.UUID | None,
    student_id: uuid.UUID | None,
    user_id: uuid.UUID | None,
    channel: str,
    top_k: int | None,
) -> None:
    """独立任务：检索 + 生成 + 落库。事件投到队列，消费者是否还活着都不影响落库。"""
    start = time.perf_counter()
    session_id_out = session_id
    session_confirmed = False
    answer_parts: list[str] = []
    citations: list = []
    actions: list = []
    is_fallback = True

    try:
        async with SessionFactory() as db:
            session = await _ensure_session(
                db, session_id, school_id=school_id, campus_id=campus_id,
                student_id=student_id, user_id=user_id, channel=channel, question=question,
            )
            session_id_out = session.id
            session_confirmed = True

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
            # 原子自增：原先的 read-modify-write 在并发提问时会丢计数
            await db.execute(
                update(ChatSession)
                .where(ChatSession.id == session.id)
                .values(message_count=func.coalesce(ChatSession.message_count, 0) + 1)
            )
            await db.commit()

            school_name, hotline = await _school_meta(db, school_id)
            try:
                hits, stats = await retrieve(db, question, school_id, campus_id, top_k=top_k)
            except Exception as exc:
                logger.exception("检索失败: %s", exc)
                hits, stats = [], {"error": str(exc)}
            faqs = await _faq_suggestions(db, school_id, campus_id, question) if not hits else []

        citations = build_citations(hits)
        actions = build_actions(question, hits)
        is_fallback = not hits
        _emit(queue, {
            "event": "meta",
            "session_id": str(session_id_out),
            "citations": citations,
            "stats": stats,
            "suggestions": faqs,
            "actions": actions,
            "model": get_provider().name,
            "degraded": degraded_info(),
        })

        if not hits:
            fallback = FALLBACK_ANSWER.format(hotline=hotline or "学校总机")
            for i in range(0, len(fallback), 12):
                piece = fallback[i : i + 12]
                answer_parts.append(piece)
                _emit(queue, {"event": "delta", "text": piece})
        else:
            messages = build_messages(
                question, hits, school_name=school_name, hotline=hotline, history=history
            )
            stream_contexts = [
                {**cite, "content": hit.content}
                for cite, hit in zip(citations, hits, strict=False)
            ]
            try:
                async for piece in get_provider().chat_stream(
                    messages, contexts=stream_contexts
                ):
                    answer_parts.append(piece)
                    _emit(queue, {"event": "delta", "text": piece})
            except Exception as exc:
                # 生成中途失败：已产出的部分照常落库，并补一句提示
                logger.exception("生成失败: %s", exc)
                tip = "\n\n（生成服务暂时不可用，请稍后重试或联系辅导员）"
                answer_parts.append(tip)
                _emit(queue, {"event": "delta", "text": tip})
    except Exception as exc:
        logger.exception("问答初始化失败: %s", exc)
        _emit(queue, {"event": "error", "message": "生成失败，请稍后重试或联系管理员"})
    finally:
        latency = int((time.perf_counter() - start) * 1000)
        message_id = ""
        # 会话未确认归属时不落库，避免把内容写进别人的会话
        if session_confirmed and session_id_out is not None:
            try:
                message_id = await _persist_answer(
                    session_id=session_id_out,
                    answer="".join(answer_parts),
                    citations=citations,
                    actions=actions,
                    latency_ms=latency,
                    is_fallback=is_fallback,
                )
            except Exception:
                logger.exception("回答落库失败 session=%s", session_id_out)
        _emit(queue, {
            "event": "done",
            "message_id": message_id,
            "session_id": str(session_id_out or ""),
            "latency_ms": latency,
            "is_fallback": is_fallback,
        })
        _emit(queue, None)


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
    """产出 SSE 事件：meta / delta / ping / done / error。

    生成与落库都跑在独立 task 里：HTTP 连接断开只会停止消费，不会连带取消生成，
    已产出的回答仍会写入会话。此前客户端一断，生成的 assistant 消息就永久丢失，
    会话里只剩一条孤立的 user 消息，下一轮 history 直接错位。
    """
    queue: asyncio.Queue = asyncio.Queue(maxsize=ANSWER_QUEUE_SIZE)
    task = asyncio.create_task(
        _answer_worker(
            queue,
            question=question,
            school_id=school_id,
            campus_id=campus_id,
            session_id=session_id,
            student_id=student_id,
            user_id=user_id,
            channel=channel,
            top_k=top_k,
        )
    )
    _ANSWER_TASKS.add(task)
    task.add_done_callback(_ANSWER_TASKS.discard)

    heartbeat = max(1, int(settings.SSE_HEARTBEAT_SEC))
    try:
        while True:
            try:
                # wait_for 只取消 queue.get()，不会波及生成任务
                event = await asyncio.wait_for(queue.get(), timeout=heartbeat)
            except TimeoutError:
                yield {"event": "ping"}
                continue
            if event is None:
                break
            yield event
    finally:
        # 消费者提前退出时不 cancel task：它还要把已生成的部分落库
        pass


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
    """一次聚合查询取齐四项指标。原先四次全表 count/avg，表大了就是四次扫描。"""
    stmt = select(
        func.count(ChatMessage.id),
        func.avg(
            case((ChatMessage.role == "assistant", ChatMessage.latency_ms))
        ),
        func.sum(case((ChatMessage.feedback == 1, 1), else_=0)),
        func.sum(case((ChatMessage.feedback == -1, 1), else_=0)),
    ).select_from(ChatMessage)
    if school_id is not None:
        stmt = stmt.join(ChatSession, ChatSession.id == ChatMessage.session_id).where(
            ChatSession.school_id == school_id
        )
    total, avg_latency, up, down = (await db.execute(stmt)).one()
    return {
        "total_queries": int(total or 0),
        "avg_latency_ms": int(avg_latency or 0),
        "feedback_up": int(up or 0),
        "feedback_down": int(down or 0),
        "provider": get_provider().name,
        "embedding_dim": settings.EMBEDDING_DIM,
        "vector_backend": settings.vector_backend,
    }


# ---------------- 结构化动作 ----------------
# 把「一句话回答」升级为「可点击办理」：按问题意图给出 1-2 个动作，
# 前端渲染成卡片按钮，点击直达地图 / 材料上传 / 选床 / 报到码等页面。

_ACTION_RULES: tuple[tuple[tuple[str, ...], dict], ...] = (
    (("地图", "怎么走", "在哪里", "位置", "导航", "路线"),
     {"type": "map", "label": "查看校园地图", "path": "/map"}),
    (("报到码", "二维码", "核验", "现场"),
     {"type": "checkin", "label": "打开报到码", "path": "/checkin-code"}),
    (("宿舍", "床位", "几人间"),
     {"type": "dorm", "label": "选择宿舍床位", "path": "/dorm"}),
    (("材料", "证件", "照片", "上传", "录取通知书"),
     {"type": "flow", "label": "去上传材料", "path": "/flow"}),
    (("接站", "到站", "车站", "班车"),
     {"type": "arrival", "label": "登记到站信息", "path": "/arrival"}),
    (("绿色通道", "缓交", "助学贷款", "困难"),
     {"type": "request", "label": "申请绿色通道", "path": "/request"}),
    (("缴费", "学费", "费用"),
     {"type": "flow", "label": "查看缴费环节", "path": "/flow"}),
)


def build_actions(question: str, hits: list) -> list[dict]:
    """按关键词意图给出可点击动作；无明确意图时给一个兜底入口。"""
    text = question or ""
    found: list[dict] = []
    for keywords, action in _ACTION_RULES:
        if any(k in text for k in keywords):
            found.append(dict(action))
        if len(found) >= 2:
            break

    if not found and hits:
        found.append({"type": "flow", "label": "查看我的报到流程", "path": "/flow"})
    return found
