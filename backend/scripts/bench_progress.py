"""报到进度查询的性能基线。

批量造学生 → 并发跑 `build_progress`，拿到 P50/P95/P99 与 QPS。

用法::

    python scripts/bench_progress.py --count 2000 --concurrency 20
    python scripts/bench_progress.py --count 2000 --concurrency 20 --keep

**数字口径**：默认跑在本地 SQLite，只能用于「同一台机器上的优化前后对比」，
不能当生产容量估算——生产是 PostgreSQL，并发模型与索引行为都不同。
要拿容量数据请在 PG 上跑：``DATABASE_URL=postgresql+asyncpg://...``。

脚本默认在结束时删除本次造的数据（student_no 以 BENCH 开头），--keep 保留。
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import delete, insert, select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db.init_db import init_db  # noqa: E402
from app.db.session import SessionFactory, session_scope  # noqa: E402
from app.models import (  # noqa: E402
    Campus,
    FlowNode,
    FlowTemplate,
    School,
    Student,
    StudentFlowProgress,
)
from app.services.flow_service import build_progress  # noqa: E402

PREFIX = "BENCH"


async def _target() -> tuple[School, Campus]:
    async with session_scope() as db:
        school = (await db.execute(select(School).limit(1))).scalar_one()
        campus = (
            await db.execute(select(Campus).where(Campus.school_id == school.id).limit(1))
        ).scalar_one()
        return school, campus


async def seed(count: int) -> list[uuid.UUID]:
    """批量造学生与进度行。一次性插入，避免逐条 flush 把时间算进基线。"""
    school, campus = await _target()
    ids: list[uuid.UUID] = []
    async with session_scope() as db:
        rows = []
        for i in range(count):
            sid = uuid.uuid4()
            ids.append(sid)
            rows.append(
                {
                    "id": sid,
                    "school_id": school.id,
                    "campus_id": campus.id,
                    "student_no": f"{PREFIX}{i:06d}",
                    "name": f"压测{i}",
                    "is_active": True,
                }
            )
        await db.execute(insert(Student), rows)

        template_id = (await db.execute(select(FlowTemplate.id).limit(1))).scalar_one()
        nodes = (
            await db.execute(
                select(FlowNode.id).where(FlowNode.template_id == template_id)
            )
        ).scalars().all()
        progress_rows = [
            {
                "id": uuid.uuid4(),
                "student_id": sid,
                "node_id": node_id,
                "template_id": template_id,
                "status": "pending",
            }
            for sid in ids
            for node_id in nodes
        ]
        if progress_rows:
            await db.execute(insert(StudentFlowProgress), progress_rows)
    return ids


async def cleanup() -> None:
    async with session_scope() as db:
        ids = (
            await db.execute(
                select(Student.id).where(Student.student_no.like(f"{PREFIX}%"))
            )
        ).scalars().all()
        if not ids:
            return
        await db.execute(
            delete(StudentFlowProgress).where(StudentFlowProgress.student_id.in_(ids))
        )
        await db.execute(delete(Student).where(Student.id.in_(ids)))
        print(f"已清理 {len(ids)} 条压测数据")


def _percentile(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(len(ordered) * ratio))
    return ordered[index]


async def bench(ids: list[uuid.UUID], concurrency: int, rounds: int) -> list[float]:
    sem = asyncio.Semaphore(concurrency)
    latencies: list[float] = []
    lock = asyncio.Lock()

    async def one(student_id: uuid.UUID) -> None:
        async with sem:
            async with SessionFactory() as db:
                student = await db.get(Student, student_id)
                started = time.perf_counter()
                await build_progress(db, student)
                cost = (time.perf_counter() - started) * 1000
            async with lock:
                latencies.append(cost)

    for _ in range(rounds):
        await asyncio.gather(*(one(sid) for sid in ids))
    return latencies


async def main(count: int, concurrency: int, rounds: int, keep: bool) -> int:
    await init_db()
    backend = "SQLite" if settings.is_sqlite else "PostgreSQL"
    print(f"后端 {backend} · 学生 {count} · 并发 {concurrency} · 轮次 {rounds}")
    if settings.is_sqlite:
        print("提示：SQLite 数字只用于本机前后对比，不能当容量估算\n")

    started = time.perf_counter()
    ids = await seed(count)
    print(f"造数完成 {len(ids)} 人，用时 {time.perf_counter() - started:.1f}s\n")

    baseline = await bench(ids[: min(len(ids), 5)], concurrency=1, rounds=1)

    started = time.perf_counter()
    latencies = await bench(ids, concurrency, rounds)
    elapsed = time.perf_counter() - started
    total = len(latencies)

    print(f"采样 {total} 次，总耗时 {elapsed:.1f}s，QPS ≈ {total / elapsed:.0f}")
    print(f"  P50  {_percentile(latencies, 0.50):7.1f} ms")
    print(f"  P95  {_percentile(latencies, 0.95):7.1f} ms")
    print(f"  P99  {_percentile(latencies, 0.99):7.1f} ms")
    print(f"  均值 {statistics.fmean(latencies):7.1f} ms")
    print(f"  最大 {max(latencies):7.1f} ms")
    if baseline:
        print(f"  （单请求冷跑参考 {baseline[0]:.1f} ms）")

    if not keep:
        await cleanup()
    else:
        print("保留压测数据（student_no 以 BENCH 开头）")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="报到进度查询性能基线")
    parser.add_argument("--count", type=int, default=1000, help="造多少学生")
    parser.add_argument("--concurrency", type=int, default=10, help="并发数")
    parser.add_argument("--rounds", type=int, default=2, help="每人跑几轮")
    parser.add_argument("--keep", action="store_true", help="保留压测数据")
    args = parser.parse_args()
    raise SystemExit(
        asyncio.run(main(args.count, args.concurrency, args.rounds, args.keep))
    )
