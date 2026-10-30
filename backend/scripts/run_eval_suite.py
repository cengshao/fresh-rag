"""统一编排毕业论文实验：隔离矩阵、并发、RAG 消融/阈值/缓存。

前置（使用独立评测库，不污染演示库）：
    $env:DATABASE_URL="sqlite+aiosqlite:///.../eval-20261030.db"
    python -m app.cli init-db
    python -m app.cli seed-demo
    python -m app.cli import-schools --dir ../datasets/schools
    python scripts/build_eval_corpus.py
    python -m app.cli index all

运行：
    python scripts/run_eval_suite.py --dataset tests/rag_eval_v2.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import subprocess
import sys
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from sqlalchemy import delete, func, select

from app.core.config import settings
from app.core.security import hash_password
from app.db.init_db import init_db
from app.db.session import SessionFactory
from app.experiments.ablation import LABELS, to_markdown
from app.experiments.concurrency import run_concurrency
from app.experiments.isolation_matrix import run_matrix
from app.models import Campus, DormBed, Role, School, Student, User
from app.rag.config import ABLATION_PRESETS, RetrievalConfig
from app.rag.evaluator import load_dataset, run_evaluation
from app.services.dorm import seed_rooms

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results" / "eval-20261030"
THRESHOLD_SWEEP = (0.18, 0.50, 0.70, 0.85)
# 评测语料约 15 篇文档；top_k 必须小于文档数，否则 Recall@K 会被“全召回”饱和
EVAL_TOP_K = 5


def _git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return "unknown"


async def _wait_health(url: str, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    async with httpx.AsyncClient(timeout=2) as client:
        while time.time() < deadline:
            try:
                if (await client.get(url)).status_code == 200:
                    return
            except Exception:
                pass
            await asyncio.sleep(0.5)
    raise RuntimeError("本地 API 未在 30 秒内就绪")


async def _run_concurrency_with_server() -> dict:
    """并发实验要求真实 127.0.0.1:8000；不存在时临时拉起 uvicorn。"""
    server: subprocess.Popen | None = None
    try:
        try:
            await _wait_health("http://127.0.0.1:8000/healthz", timeout=2)
        except RuntimeError:
            server = subprocess.Popen(
                [
                    sys.executable, "-m", "uvicorn", "app.main:app",
                    "--host", "127.0.0.1", "--port", "8000",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=os.environ.copy(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            await _wait_health("http://127.0.0.1:8000/healthz")
        return await run_concurrency()
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()


async def _prepare_fixtures() -> None:
    """补齐矩阵/并发实验需要的两校管理员与 QMU 空床。"""
    async with SessionFactory() as db:
        # 清掉上一轮中断留下的并发实验学生，避免学号唯一约束导致全部创建失败
        await db.execute(delete(Student).where(Student.student_no.like("2026CC%")))
        qmu = (
            await db.execute(select(School).where(School.code == "QMU"))
        ).scalar_one_or_none()
        if qmu is not None:
            beds = int(
                (
                    await db.execute(
                        select(func.count())
                        .select_from(DormBed)
                        .where(DormBed.school_id == qmu.id, DormBed.status == "free")
                    )
                ).scalar_one()
            )
            if beds == 0:
                campus = (
                    await db.execute(
                        select(Campus)
                        .where(Campus.school_id == qmu.id)
                        .order_by(Campus.is_main.desc())
                    )
                ).scalars().first()
                if campus is not None:
                    await seed_rooms(db, qmu.id, campus.id)

        other = (
            await db.execute(
                select(School)
                .where(School.status == "active", School.code != "QMU")
                .order_by(School.created_at)
            )
        ).scalars().first()
        if other is not None:
            exists = (
                await db.execute(select(User).where(User.username == "ljut_admin"))
            ).scalar_one_or_none()
            if exists is None:
                role = (
                    await db.execute(select(Role).where(Role.code == "school_admin"))
                ).scalar_one_or_none()
                if role is not None:
                    db.add(
                        User(
                            username="ljut_admin",
                            password_hash=hash_password("School@12345"),
                            name="矩阵 B 校管理员",
                            school_id=other.id,
                            role_id=role.id,
                            is_active=True,
                            must_change_password=False,
                        )
                    )
        await db.commit()


async def main(dataset: str, out_dir: Path) -> int:
    await init_db()
    await _prepare_fixtures()
    out_dir.mkdir(parents=True, exist_ok=True)
    cases = load_dataset(dataset)

    matrix = await run_matrix()
    (out_dir / "isolation-matrix.json").write_text(
        json.dumps(matrix, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    concurrency = await _run_concurrency_with_server()
    (out_dir / "concurrency.json").write_text(
        json.dumps(concurrency, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    groups: dict[str, dict] = {}
    for name, config in ABLATION_PRESETS.items():
        report = await run_evaluation(dataset, config=replace(config, top_k=EVAL_TOP_K))
        groups[name] = report.to_dict()
        print(f"{LABELS.get(name, name)}: recall={report.recall_at_k:.1%} "
              f"mrr={report.mrr:.3f} abstain={report.abstain_accuracy:.1%}")

    sweep: dict[str, dict] = {}
    for threshold in THRESHOLD_SWEEP:
        config = RetrievalConfig(
            use_keyword=True, use_rerank=True,
            apply_threshold=True, use_abstain=False,
            min_score=threshold, top_k=EVAL_TOP_K,
        )
        report = await run_evaluation(dataset, config=config)
        sweep[f"th={threshold:.2f}"] = report.to_dict()

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "dataset": str(dataset),
        "groups": groups,
        "sweep": sweep,
    }
    (out_dir / "rag-ablation.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "rag-ablation.md").write_text(to_markdown(payload), encoding="utf-8")

    from eval_cache import run as run_cache

    cache = await run_cache(dataset, out_dir / "cache.json")
    # 全开配置：与 B5 同参数，显式固定 top_k 便于复现
    full = await run_evaluation(
        dataset, config=replace(ABLATION_PRESETS["B5_plus_abstain"], top_k=EVAL_TOP_K)
    )
    (out_dir / "full-eval.json").write_text(
        json.dumps(full.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )

    manifest = {
        "git_commit": _git_commit(),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "platform": platform.platform(),
        "python": sys.version,
        "database": settings.resolved_database_url.split("@")[-1],
        "db_dialect": "sqlite" if settings.is_sqlite else "postgresql",
        "vector_backend": settings.vector_backend,
        "llm_provider": settings.LLM_PROVIDER,
        "embedding_provider": settings.EMBEDDING_PROVIDER or settings.LLM_PROVIDER,
        "embedding_mode": (
            "mock-feature-hash"
            if (settings.EMBEDDING_PROVIDER or settings.LLM_PROVIDER) == "mock"
            else "remote"
        ),
        "embedding_model": settings.EMBEDDING_MODEL,
        "embedding_dim": settings.EMBEDDING_DIM,
        "env": {
            "enforce_password_change": settings.ENFORCE_PASSWORD_CHANGE,
            "student_require_activation": settings.STUDENT_REQUIRE_ACTIVATION,
            "rate_limit_enabled": settings.RATE_LIMIT_ENABLED,
        },
        "dataset": str(dataset),
        "dataset_total": len(cases),
        "dataset_abstain": sum(1 for c in cases if c.should_abstain),
        "retrieval": {
            "eval_top_k": EVAL_TOP_K,
            "vector_top_k": settings.RETRIEVE_VECTOR_TOP_K,
            "keyword_top_k": settings.RETRIEVE_KEYWORD_TOP_K,
            "rerank_top_n": settings.RERANK_TOP_N,
            "score_threshold": settings.SCORE_THRESHOLD,
            "abstain_enabled": settings.RAG_ABSTAIN_ENABLED,
            "abstain_coverage": settings.RAG_ABSTAIN_COVERAGE,
        },
        "matrix": {"passed": matrix.get("passed"), "total": matrix.get("total")},
        "concurrency": concurrency,
        "cache": cache,
        "full_eval": {
            "recall_at_k": full.recall_at_k,
            "mrr": full.mrr,
            "abstain_accuracy": full.abstain_accuracy,
        },
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"结果已写入 {out_dir}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default="tests/rag_eval_v2.jsonl")
    parser.add_argument("--out", default=str(RESULTS))
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(args.dataset, Path(args.out))))
