"""一键催办：逐条 flush 与批量写入的耗时对比。

在临时库上造 N 名未开始新生，分别跑旧实现（内联复现）与新实现，输出耗时与 INSERT 次数。
不读写 backend/data 下的业务库。

用法（在 backend 目录）：
    python scripts/bench_remind.py --students 3000
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_TMP = Path(tempfile.mkdtemp(prefix="bench_remind_"))
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{(_TMP / 'bench.db').as_posix()}"
os.environ["SEED_ON_STARTUP"] = "false"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["UPLOAD_DIR"] = str(_TMP / "uploads")
os.environ["LOG_DIR"] = str(_TMP / "logs")
os.environ["SECRET_KEY"] = "bench-secret-key-0123456789abcdefghijklmn"

from sqlalchemy import delete, event, select  # noqa: E402

from app.db.init_db import init_db  # noqa: E402
from app.db.seed import seed_demo_school  # noqa: E402
from app.db.session import session_scope  # noqa: E402
from app.models import Message, School, Student, StudentFlowProgress  # noqa: E402
from app.services.message import push_reminder, send  # noqa: E402


async def _old_impl(db, school_id):
    """改动前的实现，原样复现作为基线。"""
    started = set(
        (
            await db.execute(
                select(StudentFlowProgress.student_id)
                .join(Student, Student.id == StudentFlowProgress.student_id)
                .where(
                    Student.school_id == school_id,
                    StudentFlowProgress.status.in_(("submitted", "verified", "completed")),
                )
                .distinct()
            )
        ).scalars().all()
    )
    students = (
        await db.execute(
            select(Student.id).where(
                Student.school_id == school_id,
                Student.checkin_status == "not_started",
                Student.is_active.is_(True),
            )
        )
    ).scalars().all()
    targets = [s for s in students if s not in started]
    for sid in targets:
        await send(
            db,
            school_id=school_id,
            title="你的报到流程还没开始",
            body="登录后可在线完成信息确认、材料上传与缴费，现场只需核验身份。",
            audience="student",
            student_id=sid,
            category="todo",
            link_type="flow",
            link_id="",
            is_auto=True,
            sender_name="迎新助手",
        )
    return len(targets)


async def _count_inserts(db, fn, school_id):
    stmts: list[str] = []

    def _record(conn, cursor, statement, params, context, executemany):
        if statement.lstrip().upper().startswith("INSERT"):
            stmts.append(statement)

    engine = db.bind
    event.listen(engine.sync_engine, "before_cursor_execute", _record)
    try:
        sent = await fn(db, school_id)
        await db.flush()
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _record)
    return sent, len(stmts)


async def main(total: int) -> None:
    await init_db()
    async with session_scope() as db:
        await seed_demo_school(db)
    async with session_scope() as db:
        school = (await db.execute(select(School).where(School.code == "QMU"))).scalar_one()
        campus_id = school.campuses[0].id
        db.add_all(
            [
                Student(
                    school_id=school.id,
                    campus_id=campus_id,
                    student_no=f"B{i:06d}",
                    name=f"压测{i}",
                    checkin_status="not_started",
                    is_active=True,
                )
                for i in range(total)
            ]
        )
        await db.flush()
        school_id = school.id

    async with session_scope() as db:
        await db.execute(delete(Message).where(Message.school_id == school_id))
        await db.flush()
        t0 = time.perf_counter()
        old_sent, old_inserts = await _count_inserts(db, _old_impl, school_id)
        old_cost = time.perf_counter() - t0

    async with session_scope() as db:
        await db.execute(
            delete(Message).where(Message.school_id == school_id, Message.is_auto.is_(True))
        )
        await db.flush()
        t0 = time.perf_counter()
        new_sent, new_inserts = await _count_inserts(db, push_reminder, school_id)
        new_cost = time.perf_counter() - t0

    print(f"\n新生人数：{total}")
    print(f"{'实现':<12}{'耗时(ms)':>10}{'INSERT 次数':>12}{'下发人数':>10}")
    print(f"{'逐条 flush':<12}{old_cost * 1000:>10.0f}{old_inserts:>12}{old_sent:>10}")
    print(f"{'批量写入':<12}{new_cost * 1000:>10.0f}{new_inserts:>12}{new_sent:>10}")
    if new_cost > 0:
        print(f"\n提速约 {old_cost / new_cost:.0f}×，INSERT 次数 {old_inserts} → {new_inserts}")
    print(f"临时库：{_TMP / 'bench.db'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--students", type=int, default=3000)
    asyncio.run(main(parser.parse_args().students))
