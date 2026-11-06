"""一键催办：筛选下推、批量写入、幂等与软删除排除。

原实现是「全量捞在校生 → Python 集合差 → 逐生 send()+flush」，
单校四千人就是四千次数据库往返；这里锁住新实现的三个关键行为。
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, event, func, select

from app.db.session import session_scope
from app.models import FlowNode, FlowTemplate, Message, School, Student, StudentFlowProgress
from app.services.message import push_reminder

pytestmark = pytest.mark.asyncio

TITLE = "你的报到流程还没开始"


async def _ctx(db):
    school = (await db.execute(select(School).where(School.code == "QMU"))).scalar_one()
    node = (
        await db.execute(
            select(FlowNode)
            .join(FlowTemplate, FlowTemplate.id == FlowNode.template_id)
            .where(FlowTemplate.school_id == school.id)
            .order_by(FlowNode.order_no)
            .limit(1)
        )
    ).scalars().first()
    assert node is not None, "演示学校应至少有一个流程节点"
    return school, school.campuses[0].id, node


def _student(school_id, campus_id, no: str, *, deleted: bool = False) -> Student:
    return Student(
        school_id=school_id,
        campus_id=campus_id,
        student_no=no,
        name=f"催办{no[-4:]}",
        checkin_status="not_started",
        is_active=True,
        deleted_at=datetime.now(UTC) if deleted else None,
    )


async def _reset_today(db, school_id):
    """清掉今天的自动待办，保证每个用例从干净状态开始。"""
    await db.execute(
        delete(Message).where(
            Message.school_id == school_id,
            Message.is_auto.is_(True),
            Message.category == "todo",
        )
    )


async def _count_for(db, school_id, student_ids):
    rows = (
        await db.execute(
            select(Message.student_id, func.count())
            .where(Message.school_id == school_id, Message.student_id.in_(student_ids))
            .group_by(Message.student_id)
        )
    ).all()
    return dict(rows)


async def test_remind_skips_started_and_deleted(prepared_db):
    async with session_scope() as db:
        school, campus_id, node = await _ctx(db)
        await _reset_today(db, school.id)

        fresh = _student(school.id, campus_id, "T9000001")
        started = _student(school.id, campus_id, "T9000002")
        removed = _student(school.id, campus_id, "T9000003", deleted=True)
        db.add_all([fresh, started, removed])
        await db.flush()
        db.add(
            StudentFlowProgress(
                student_id=started.id,
                template_id=node.template_id,
                node_id=node.id,
                status="submitted",
            )
        )
        await db.flush()

        sent = await push_reminder(db, school.id)
        await db.flush()

        assert sent >= 1
        counts = await _count_for(db, school.id, [fresh.id, started.id, removed.id])
        assert counts.get(fresh.id) == 1, "未开始的新生应收到 1 条"
        assert counts.get(started.id) is None, "已有进度记录的新生不应再收到"
        assert counts.get(removed.id) is None, "软删除的新生不应收到提醒"

        title = (
            await db.execute(select(Message.title).where(Message.student_id == fresh.id))
        ).scalar_one()
        assert title == TITLE


async def test_remind_is_idempotent_within_a_day(prepared_db):
    async with session_scope() as db:
        school, campus_id, _ = await _ctx(db)
        await _reset_today(db, school.id)
        db.add(_student(school.id, campus_id, "T9000011"))
        await db.flush()

        first = await push_reminder(db, school.id)
        await db.flush()
        second = await push_reminder(db, school.id)
        await db.flush()

        assert first >= 1
        assert second == 0, "同一天第二次催办应直接返回 0，不重复下发"


async def test_remind_writes_in_batches(prepared_db):
    """600 名新生只应产生个位数 INSERT，而不是 600 次往返。"""
    async with session_scope() as db:
        school, campus_id, _ = await _ctx(db)
        await _reset_today(db, school.id)

        total = 600
        created = [_student(school.id, campus_id, f"TB{i:05d}") for i in range(total)]
        db.add_all(created)
        await db.flush()
        mine = [s.id for s in created]

        inserts: list[str] = []

        def _record(conn, cursor, statement, params, context, executemany):
            if statement.lstrip().upper().startswith("INSERT"):
                inserts.append(statement)

        engine = db.bind
        event.listen(engine.sync_engine, "before_cursor_execute", _record)
        try:
            sent = await push_reminder(db, school.id)
            await db.flush()
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", _record)

        assert sent >= total
        stored = (
            await db.execute(
                select(func.count()).select_from(Message).where(
                    Message.school_id == school.id,
                    Message.title == TITLE,
                    Message.student_id.in_(mine),
                )
            )
        ).scalar_one()
        assert stored == total
        assert len(inserts) <= 5, f"600 人应批量写入，实际 {len(inserts)} 次 INSERT"


async def test_remind_skips_when_lock_is_held(prepared_db, monkeypatch):
    """worker 与管理员手动催办并发时，抢不到锁的一方直接跳过，不能重复下发。"""
    from app.core import locks

    async def _busy(db, key):
        return False

    monkeypatch.setattr(locks, "try_lock", _busy)

    async with session_scope() as db:
        school, campus_id, _ = await _ctx(db)
        await _reset_today(db, school.id)
        db.add(_student(school.id, campus_id, "T9000021"))
        await db.flush()

        assert await push_reminder(db, school.id) == 0
        stored = (
            await db.execute(
                select(func.count()).select_from(Message).where(
                    Message.school_id == school.id, Message.title == TITLE
                )
            )
        ).scalar_one()
        assert stored == 0
