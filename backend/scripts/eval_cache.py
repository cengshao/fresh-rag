"""冷/热向量缓存对比（仅对 SQLite/本地向量矩阵有意义的结论）。

用法（需先准备好评测库）：
    cd backend
    python scripts/eval_cache.py --dataset tests/rag_eval_v2.jsonl \
        --out ../results/eval-20261030/cache.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.core.config import settings
from app.db.init_db import init_db
from app.db.session import SessionFactory
from app.models import Campus, School
from app.rag.config import RetrievalConfig
from app.rag.evaluator import load_dataset
from app.rag.retriever import retrieve
from app.rag.store import get_vector_store


def _pct(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * ratio))))
    return round(float(ordered[index]), 2)


async def _measure(questions: list[str], school_id, campus_id, *, cold: bool) -> list[float]:
    samples: list[float] = []
    async with SessionFactory() as db:
        for question in questions:
            if cold:
                get_vector_store().invalidate(school_id)
            started = time.perf_counter()
            await retrieve(
                db,
                question,
                school_id,
                campus_id,
                config=RetrievalConfig(
                    use_keyword=True,
                    use_rerank=True,
                    apply_threshold=False,
                    use_abstain=False,
                ),
            )
            samples.append((time.perf_counter() - started) * 1000)
    return samples


async def run(dataset: str, out: Path, limit: int = 20) -> dict:
    await init_db()
    cases = [c for c in load_dataset(dataset) if not c.should_abstain][:limit]
    questions = [c.question for c in cases]
    if not questions:
        raise RuntimeError("数据集里没有可回答样本")

    async with SessionFactory() as db:
        school = (
            await db.execute(select(School).where(School.code == "EVAL"))
        ).scalar_one_or_none()
        if school is None:
            school = (await db.execute(select(School).order_by(School.created_at))).scalars().first()
        if school is None:
            raise RuntimeError("没有可用学校，请先构建评测库")
        campus = (
            await db.execute(
                select(Campus)
                .where(Campus.school_id == school.id)
                .order_by(Campus.is_main.desc())
            )
        ).scalars().first()

    # 预热一次，确保 warm 组不包含首次连接/驱动初始化
    await _measure(questions[:1], school.id, campus.id if campus else None, cold=False)
    warm = await _measure(questions, school.id, campus.id if campus else None, cold=False)
    cold = await _measure(questions, school.id, campus.id if campus else None, cold=True)

    payload = {
        "dataset": str(dataset),
        "samples": len(questions),
        "vector_backend": settings.vector_backend,
        "note": "缓存结论只对 SQLite/PythonVectorStore 成立；pgvector 由数据库索引承担，无进程内矩阵缓存。",
        "warm": {
            "avg_ms": round(statistics.mean(warm), 2),
            "p50_ms": _pct(warm, 0.50),
            "p95_ms": _pct(warm, 0.95),
        },
        "cold": {
            "avg_ms": round(statistics.mean(cold), 2),
            "p50_ms": _pct(cold, 0.50),
            "p95_ms": _pct(cold, 0.95),
        },
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default="tests/rag_eval_v2.jsonl")
    parser.add_argument("--out", default="../results/eval-20261030/cache.json")
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()
    payload = asyncio.run(run(args.dataset, Path(args.out), args.limit))
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
