"""未读数口径：过期消息、已读但不可见、列表与角标一致性。

原实现是 `max(0, 总数 - 该生已读记录数)`，而已读记录不校验消息本来是否可见，
过期消息、换院系后不再命中受众的消息都会继续占着已读记录，把未读数压低。
这里把「可见性」相关的三个边界钉死。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select

from app.db.session import session_scope
from app.models import Message, MessageRead, School, Student
from app.services.message import send, unread_count

pytestmark = pytest.mark.asyncio

TAG = "unread-test"


async def _demo_student(db) -> Student:
    school = (await db.execute(select(School).where(School.code == "QMU"))).scalar_one()
    return (
        await db.execute(
            select(Student).where(
                Student.school_id == school.id, Student.student_no == "2026010101"
            )
        )
    ).scalar_one()


async def _cleanup() -> None:
    """只清本文件造的消息，不碰种子数据。"""
    async with session_scope() as db:
        ids = (
            await db.execute(select(Message.id).where(Message.category == TAG))
        ).scalars().all()
        if ids:
            await db.execute(delete(MessageRead).where(MessageRead.message_id.in_(ids)))
            await db.execute(delete(Message).where(Message.id.in_(ids)))


async def test_expired_message_is_not_counted(prepared_db):
    await _cleanup()
    async with session_scope() as db:
        student = await _demo_student(db)
        base = await unread_count(db, student)

        await send(
            db, school_id=student.school_id, title="已过期", category=TAG,
            audience="student", student_id=student.id,
            expires_at=datetime.now(UTC) - timedelta(hours=1),
        )
        await send(
            db, school_id=student.school_id, title="仍有效", category=TAG,
            audience="student", student_id=student.id,
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        await db.flush()

        assert await unread_count(db, student) == base + 1, "只有未过期的那条计入未读"
    await _cleanup()


async def test_read_but_expired_does_not_shrink_unread(prepared_db):
    """已读过、随后过期的消息，不能反过来把未读数压低。"""
    await _cleanup()
    async with session_scope() as db:
        student = await _demo_student(db)
        base = await unread_count(db, student)

        msg = await send(
            db, school_id=student.school_id, title="先可见后过期", category=TAG,
            audience="student", student_id=student.id,
        )
        await db.flush()
        assert await unread_count(db, student) == base + 1

        db.add(MessageRead(message_id=msg.id, student_id=student.id, read_at=datetime.now(UTC)))
        await db.flush()
        assert await unread_count(db, student) == base

        msg.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await db.flush()
        # 旧实现：总数减 1、已读记录仍占 1 → base-1（被 max(0,) 掩盖成少算）
        assert await unread_count(db, student) == base, "过期消息的已读记录不得参与计数"
    await _cleanup()


async def test_list_unread_matches_badge_across_pages(client, student_headers, prepared_db):
    """列表返回的 unread 必须是全量未读，不能是当前页未读。"""
    await _cleanup()
    async with session_scope() as db:
        student = await _demo_student(db)
        for i in range(3):
            await send(
                db, school_id=student.school_id, title=f"列表口径 {i}", category=TAG,
                audience="student", student_id=student.id,
            )
        await db.flush()

    badge = (
        await client.get("/api/v1/student/messages/unread", headers=student_headers)
    ).json()["count"]
    first = (
        await client.get(
            "/api/v1/student/messages", params={"page": 1, "size": 2}, headers=student_headers
        )
    ).json()
    second = (
        await client.get(
            "/api/v1/student/messages", params={"page": 2, "size": 2}, headers=student_headers
        )
    ).json()

    assert first["unread"] == badge
    assert second["unread"] == badge, "翻到第二页时角标不应变成 0 或页内计数"
    await _cleanup()


async def test_cannot_mark_invisible_message(client, student_headers, prepared_db):
    """发给别人的消息，标记已读必须 404，不能写成已读记录。"""
    await _cleanup()
    mid = ""
    async with session_scope() as db:
        student = await _demo_student(db)
        other_id = (
            await db.execute(
                select(Student.id).where(
                    Student.school_id == student.school_id, Student.id != student.id
                ).limit(1)
            )
        ).scalar_one_or_none()
        msg = await send(
            db, school_id=student.school_id, title="别人的消息", category=TAG,
            audience="student", student_id=other_id or uuid.uuid4(),
        )
        await db.flush()
        mid = str(msg.id)

    res = await client.post(f"/api/v1/student/messages/{mid}/read", headers=student_headers)
    assert res.status_code == 404, res.text
    await _cleanup()


async def test_mark_read_is_idempotent(client, student_headers, prepared_db):
    """重复点已读不能因唯一约束冲突返回 500。"""
    await _cleanup()
    mid = ""
    async with session_scope() as db:
        student = await _demo_student(db)
        msg = await send(
            db, school_id=student.school_id, title="重复已读", category=TAG,
            audience="student", student_id=student.id,
        )
        await db.flush()
        mid = str(msg.id)

    first = await client.post(f"/api/v1/student/messages/{mid}/read", headers=student_headers)
    second = await client.post(f"/api/v1/student/messages/{mid}/read", headers=student_headers)

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert second.json()["is_read"] is True
    await _cleanup()
