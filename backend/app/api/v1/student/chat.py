"""学生端—AI 智能问答（SSE 流式）。"""

from __future__ import annotations

import asyncio
import json
import uuid

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_student
from app.core.exceptions import NotFoundError
from app.core.logging import get_logger
from app.db.session import get_db
from app.models import ChatMessage, ChatSession, Faq, Student
from app.schemas.common import Message
from app.schemas.knowledge import AskRequest, ChatMessageOut, ChatSessionOut, FeedbackRequest
from app.services.chat_service import ensure_session_owner, stream_answer

router = APIRouter(prefix="/chat", tags=["学生端-智能问答"])

logger = get_logger(__name__)

SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/stream", summary="提问（SSE 流式返回）")
async def ask_stream(
    payload: AskRequest,
    student: Student = Depends(get_current_student),
):
    # 只在入口用一次性会话做归属校验，不把连接占在整段 SSE 流式响应上
    from app.db.session import SessionFactory

    async with SessionFactory() as db:
        await ensure_session_owner(db, payload.session_id, student_id=student.id)

    async def generator():
        agen = stream_answer(
            question=payload.question,
            school_id=student.school_id,
            campus_id=student.campus_id,
            session_id=payload.session_id,
            student_id=student.id,
            channel="h5",
            top_k=payload.top_k,
        )
        try:
            async for chunk in agen:
                event = chunk.pop("event", "delta")
                # 心跳用 SSE 注释帧：没有 data: 行，前端解析器会直接忽略
                if event == "ping":
                    yield ": ping\n\n"
                    continue
                yield _sse(event, chunk)
        except Exception as exc:  # 流式响应中不能再抛 HTTP 异常
            # 不把上游异常文本回给客户端：可能包含模型 Key、内网地址或 SQL 片段
            logger.exception("流式问答失败: %s", exc)
            yield _sse("error", {"message": "生成失败，请稍后重试或联系管理员"})
        except asyncio.CancelledError:
            # 客户端断开：显式放行，finally 里只负责收尾
            raise
        finally:
            # 关闭生成器会触发 stream_answer 的清理；已经产出的回答由内部任务负责落库。
            # 这里不能再 yield（GeneratorExit 传播期间 yield 会抛
            # RuntimeError: async generator ignored GeneratorExit）。
            await agen.aclose()

    return StreamingResponse(generator(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.get("/presets", summary="分组快捷问题（来自本校热门 FAQ）")
async def chat_presets(
    student: Student = Depends(get_current_student), db: AsyncSession = Depends(get_db)
):
    """按 FAQ 分类聚合成 4 组，每组最多 4 条，供聊天页空态展示。

    前端不再硬编码问题，学校补 FAQ 后聊天页自动更新。
    """
    rows = (
        await db.execute(
            select(Faq)
            .where(Faq.school_id == student.school_id, Faq.is_active.is_(True))
            .order_by(Faq.is_hot.desc(), Faq.sort_order)
            .limit(60)
        )
    ).scalars().all()

    groups: dict[str, list[str]] = {}
    for faq in rows:
        label = (faq.category or "常见问题").strip()
        bucket = groups.setdefault(label, [])
        if len(bucket) < 4 and faq.question not in bucket:
            bucket.append(faq.question)

    ordered = sorted(groups.items(), key=lambda kv: -len(kv[1]))[:4]
    return [
        {"key": f"g{idx}", "label": label, "questions": questions}
        for idx, (label, questions) in enumerate(ordered, start=1)
    ]


@router.get("/sessions", response_model=list[ChatSessionOut], summary="我的会话列表")
async def my_sessions(
    student: Student = Depends(get_current_student), db: AsyncSession = Depends(get_db)
):
    rows = (
        await db.execute(
            select(ChatSession)
            .where(
                ChatSession.student_id == student.id,
                ChatSession.school_id == student.school_id,
            )
            .order_by(ChatSession.updated_at.desc())
            .limit(30)
        )
    ).scalars().all()
    return list(rows)


@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessageOut], summary="会话消息")
async def session_messages(
    session_id: uuid.UUID,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    session = (
        await db.execute(
            select(ChatSession).where(
                ChatSession.id == session_id, ChatSession.student_id == student.id
            )
        )
    ).scalar_one_or_none()
    if session is None:
        raise NotFoundError("会话不存在")
    rows = (
        await db.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at)
        )
    ).scalars().all()
    return list(rows)


@router.delete("/sessions/{session_id}", response_model=Message, summary="删除会话")
async def delete_session(
    session_id: uuid.UUID,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    session = (
        await db.execute(
            select(ChatSession).where(
                ChatSession.id == session_id, ChatSession.student_id == student.id
            )
        )
    ).scalar_one_or_none()
    if session is None:
        raise NotFoundError("会话不存在")
    await db.delete(session)
    await db.commit()
    return Message(message="会话已删除")


@router.post("/messages/{message_id}/feedback", response_model=Message, summary="回答反馈")
async def feedback(
    message_id: uuid.UUID,
    payload: FeedbackRequest,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    message = (
        await db.execute(
            select(ChatMessage)
            .join(ChatSession, ChatSession.id == ChatMessage.session_id)
            .where(ChatMessage.id == message_id, ChatSession.student_id == student.id)
        )
    ).scalar_one_or_none()
    if message is None:
        raise NotFoundError("消息不存在")
    message.feedback = payload.feedback
    await db.commit()
    return Message(message="感谢你的反馈")


@router.get("/suggestions", summary="推荐问题")
async def suggestions(
    student: Student = Depends(get_current_student),
    limit: int = Query(6, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(Faq)
            .where(Faq.school_id == student.school_id, Faq.is_active.is_(True))
            .order_by(Faq.is_hot.desc(), Faq.sort_order)
            .limit(limit)
        )
    ).scalars().all()
    return [{"question": f.question, "category": f.category} for f in rows]
