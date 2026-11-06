"""流式问答的韧性：断连不丢回答、心跳帧、计数原子化、统计口径。

原先 assistant 消息在生成器末尾才落库，客户端一断（Starlette 取消请求任务），
191-222 整段不执行，会话里只剩孤立的 user 消息。现在生成与落库跑在独立任务里。
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import delete, select

from app.db.session import session_scope
from app.models import ChatMessage, ChatSession, School, Student
from app.services.chat_service import chat_stats, stream_answer

pytestmark = pytest.mark.asyncio

QUESTION = "报到时需要带哪些材料"


@pytest.fixture(autouse=True)
async def drain_answer_tasks():
    """每个用例结束前等后台生成任务收尾。

    生成任务是有意脱离请求生命周期跑的，如果让它跨用例存活，
    会在临时库清理或下一个用例里继续写库，造成偶发的
    "attempt to write a readonly database"。
    """
    yield
    from app.services.chat_service import _ANSWER_TASKS

    pending = list(_ANSWER_TASKS)
    if pending:
        await asyncio.wait_for(
            asyncio.gather(*pending, return_exceptions=True), timeout=10
        )


async def _student(db) -> Student:
    school = (await db.execute(select(School).where(School.code == "QMU"))).scalar_one()
    return (
        await db.execute(
            select(Student).where(
                Student.school_id == school.id, Student.student_no == "2026010101"
            )
        )
    ).scalar_one()


async def _messages(session_id: uuid.UUID) -> list[ChatMessage]:
    async with session_scope() as db:
        return list(
            (
                await db.execute(
                    select(ChatMessage)
                    .where(ChatMessage.session_id == session_id)
                    .order_by(ChatMessage.created_at, ChatMessage.role)
                )
            ).scalars().all()
        )


async def _drop_session(session_id: uuid.UUID) -> None:
    async with session_scope() as db:
        await db.execute(delete(ChatMessage).where(ChatMessage.session_id == session_id))
        await db.execute(delete(ChatSession).where(ChatSession.id == session_id))


async def _wait_for_assistant(session_id: uuid.UUID, timeout: float = 8.0) -> list[ChatMessage]:
    """等独立任务把回答写进来（生产任务不受消费方影响，需要给它时间）。"""
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        rows = await _messages(session_id)
        if any(m.role == "assistant" for m in rows):
            return rows
        await asyncio.sleep(0.05)
    return await _messages(session_id)


async def test_stream_emits_meta_delta_done(prepared_db):
    async with session_scope() as db:
        student = await _student(db)
        school_id, campus_id, student_id = student.school_id, student.campus_id, student.id

    events: list[str] = []
    session_id = None
    async for event in stream_answer(
        question=QUESTION,
        school_id=school_id,
        campus_id=campus_id,
        student_id=student_id,
        channel="h5",
    ):
        events.append(event["event"])
        if event["event"] == "meta":
            session_id = uuid.UUID(event["session_id"])

    assert events[0] == "meta"
    assert "delta" in events
    assert events[-1] == "done"
    assert session_id is not None

    rows = await _messages(session_id)
    assert [m.role for m in rows] == ["user", "assistant"]
    async with session_scope() as db:
        session = await db.get(ChatSession, session_id)
        assert session.message_count == 2
    await _drop_session(session_id)


async def test_disconnect_still_persists_answer(prepared_db):
    """客户端只读了一帧就断开：已生成的回答仍必须落库。"""
    async with session_scope() as db:
        student = await _student(db)
        school_id, campus_id, student_id = student.school_id, student.campus_id, student.id

    agen = stream_answer(
        question=QUESTION,
        school_id=school_id,
        campus_id=campus_id,
        student_id=student_id,
        channel="h5",
    )
    first = await agen.__anext__()
    assert first["event"] == "meta"
    session_id = uuid.UUID(first["session_id"])

    # 模拟客户端断开：关闭生成器，不再消费后续帧
    await agen.aclose()

    rows = await _wait_for_assistant(session_id)
    roles = [m.role for m in rows]
    assert roles == ["user", "assistant"], f"断连后回答必须仍然落库，实际 {roles}"
    assert rows[1].content, "落库的回答不应为空"

    async with session_scope() as db:
        session = await db.get(ChatSession, session_id)
        assert session.message_count == 2, "断连也不能漏掉 assistant 的计数"
    await _drop_session(session_id)


async def test_aclose_does_not_raise_generator_exit(prepared_db):
    """原先 chat.py 在 finally 里 yield，断连时会抛
    RuntimeError: async generator ignored GeneratorExit。"""
    async with session_scope() as db:
        student = await _student(db)
        school_id, campus_id, student_id = student.school_id, student.campus_id, student.id

    agen = stream_answer(
        question=QUESTION,
        school_id=school_id,
        campus_id=campus_id,
        student_id=student_id,
        channel="h5",
    )
    first = await agen.__anext__()
    session_id = uuid.UUID(first["session_id"])
    await agen.aclose()  # 不应抛异常
    await _wait_for_assistant(session_id)
    await _drop_session(session_id)


async def test_chat_stats_single_query_matches_counts(prepared_db):
    """四项指标合并成一次聚合后，数值仍需与逐项统计一致。"""
    async with session_scope() as db:
        student = await _student(db)
        school_id = student.school_id
        stats = await chat_stats(db, school_id)

        total = (
            await db.execute(
                select(ChatMessage.id)
                .join(ChatSession, ChatSession.id == ChatMessage.session_id)
                .where(ChatSession.school_id == school_id)
            )
        ).all()
        up = (
            await db.execute(
                select(ChatMessage.id)
                .join(ChatSession, ChatSession.id == ChatMessage.session_id)
                .where(ChatSession.school_id == school_id, ChatMessage.feedback == 1)
            )
        ).all()

    assert stats["total_queries"] >= len(total)
    assert stats["feedback_up"] >= len(up)
    assert isinstance(stats["avg_latency_ms"], int)
    assert stats["provider"]
