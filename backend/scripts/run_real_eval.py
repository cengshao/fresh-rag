"""真实模型/真实向量验收：复制评测库、重建 EVAL 索引、跑 60 条评测。

不输出 API Key；结果写入 results/eval-real-20261030/。
用法：
    cd backend
    python scripts/run_real_eval.py
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC_DB = ROOT / "backend" / "data" / "eval-20261030.db"
DST_DB = ROOT / "backend" / "data" / "eval-real-20261030.db"
OUT = ROOT / "results" / "eval-real-20261030"
DATASET = ROOT / "backend" / "tests" / "rag_eval_v2.jsonl"

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DST_DB.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))


def _git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
    except Exception:
        return "unknown"


async def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SRC_DB, DST_DB)

    from sqlalchemy import func, select

    from app.core.config import settings
    from app.db.session import SessionFactory
    from app.models import KbChunk, KbDocument, School
    from app.rag.evaluator import run_evaluation
    from app.rag.indexer import index_document
    from app.rag.provider import get_provider, reset_provider

    reset_provider()
    async with SessionFactory() as db:
        school = (
            await db.execute(select(School).where(School.code == "EVAL"))
        ).scalar_one()
        docs = (
            await db.execute(select(KbDocument).where(KbDocument.school_id == school.id))
        ).scalars().all()
        doc_count = len(docs)
        chunk_count = int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(KbChunk)
                    .where(KbChunk.school_id == school.id)
                )
            ).scalar_one()
        )

    reindexed = 0
    for doc in docs:
        result = await index_document(doc.id, force=True)
        if result.get("status") == "ready":
            reindexed += 1
        print(f"reindex {doc.title[:30]} -> {result.get('status')}")

    report = await run_evaluation(str(DATASET))
    payload = report.to_dict()
    (OUT / "full-eval.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    chat_probe = ""
    try:
        provider = get_provider()
        chunks: list[str] = []
        async for token in provider.chat_stream(
            [{"role": "user", "content": "只回复四个字：连接正常"}], max_tokens=32
        ):
            chunks.append(token)
            if sum(len(x) for x in chunks) >= 80:
                break
        chat_probe = "".join(chunks).strip()[:200]
    except Exception as exc:  # 不打印密钥，只记录异常类型
        chat_probe = f"CHAT_PROBE_FAILED: {type(exc).__name__}"

    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "commit": _git_commit(),
        "database": DST_DB.as_posix(),
        "provider": settings.LLM_PROVIDER,
        "embedding_provider": settings.EMBEDDING_PROVIDER or settings.LLM_PROVIDER,
        "chat_model": settings.CHAT_MODEL,
        "embedding_model": settings.EMBEDDING_MODEL,
        "embedding_dim": settings.EMBEDDING_DIM,
        "dataset": str(DATASET),
        "documents": doc_count,
        "chunks": chunk_count,
        "reindexed": reindexed,
        "chat_probe": chat_probe,
        "metrics": {
            "total": payload["total"],
            "answerable_total": payload["answerable_total"],
            "abstain_total": payload["abstain_total"],
            "recall_at_k": payload["recall_at_k"],
            "mrr": payload["mrr"],
            "keyword_hit_rate": payload["keyword_hit_rate"],
            "citation_hit_rate": payload["citation_hit_rate"],
            "abstain_accuracy": payload["abstain_accuracy"],
            "avg_latency_ms": payload["avg_latency_ms"],
            "latency_p50_ms": payload["latency_p50_ms"],
            "latency_p95_ms": payload["latency_p95_ms"],
        },
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(manifest["metrics"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except SystemExit:
        raise
    except Exception:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "FAILED.md").write_text(
            "# 真实模型验收失败\n\n```text\n" + traceback.format_exc()[:4000] + "\n```\n",
            encoding="utf-8",
        )
        traceback.print_exc()
        raise SystemExit(1)
