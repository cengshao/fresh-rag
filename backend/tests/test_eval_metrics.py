"""评测指标口径：Recall/MRR/Citation 只统计可回答样本，拒答单独统计。"""

from __future__ import annotations

import json
import uuid

import pytest

from app.rag import evaluator
from app.rag.reranker import RankedHit

pytestmark = pytest.mark.asyncio


def _hit() -> RankedHit:
    return RankedHit(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_title="2026级新生报到手册",
        content="报到需要携带录取通知书",
        heading="材料准备",
        page_no=1,
        vector_score=0.9,
        keyword_score=0.8,
        rrf_score=0.5,
        rerank_score=0.8,
    )


async def test_metrics_use_separate_answerable_and_abstain_denominators(
    tmp_path, demo_campus_id, monkeypatch
):
    dataset = tmp_path / "eval.jsonl"
    rows = [
        {
            "question": "报到要带什么",
            "layer": "fact",
            "expected_keywords": ["录取通知书"],
            "relevant_docs": ["2026级新生报到手册"],
        },
        {
            "question": "报到地点在哪",
            "layer": "fact",
            "expected_keywords": ["录取通知书"],
            "relevant_docs": ["2026级新生报到手册"],
        },
        {"question": "校长是谁", "layer": "abstain", "should_abstain": True},
    ]
    dataset.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8"
    )

    async def fake_retrieve(db, query, school_id, campus_id=None, config=None):
        if query == "校长是谁":
            return [], {"latency_ms": 30}
        return [_hit()], {"latency_ms": 10}

    monkeypatch.setattr(evaluator, "retrieve", fake_retrieve)
    report = await evaluator.run_evaluation(dataset, campus_id=demo_campus_id)

    assert report.total == 3
    assert report.answerable_total == 2
    assert report.abstain_total == 1
    assert report.recall_at_k == 1.0
    assert report.mrr == 1.0
    assert report.citation_hit_rate == 1.0
    assert report.abstain_accuracy == 1.0
    assert report.latency_p50_ms == 10
    assert report.latency_p95_ms == 30
    assert report.by_layer["abstain"]["abstain"] == 1.0
