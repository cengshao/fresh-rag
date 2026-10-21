"""RAG 评测：召回率、MRR 与答案关键词命中率。

数据集格式（JSON Lines）：
    {"question": "报到需要带哪些材料？", "expected_keywords": ["录取通知书"], "relevant_docs": ["2026级新生报到手册"]}
"""

from __future__ import annotations

import json
import statistics
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select

from app.db.session import SessionFactory
from app.models import Campus
from app.rag.retriever import retrieve


@dataclass
class EvalCase:
    question: str
    expected_keywords: list[str] = field(default_factory=list)
    relevant_docs: list[str] = field(default_factory=list)


@dataclass
class EvalReport:
    total: int = 0
    recall_at_k: float = 0.0
    mrr: float = 0.0
    keyword_hit_rate: float = 0.0
    avg_latency_ms: float = 0.0
    empty_recall: int = 0
    details: list[dict] = field(default_factory=list)

    def to_text(self) -> str:
        lines = [
            "================ RAG 评测报告 ================",
            f"样本数        : {self.total}",
            f"Recall@K      : {self.recall_at_k:.2%}",
            f"MRR           : {self.mrr:.3f}",
            f"关键词命中率  : {self.keyword_hit_rate:.2%}",
            f"平均检索耗时  : {self.avg_latency_ms:.0f} ms",
            f"零召回样本    : {self.empty_recall}",
            "----------------------------------------------",
        ]
        for item in self.details:
            flag = "PASS" if item["hit"] else "FAIL"
            lines.append(
                f"[{flag}] {item['question']}  rank={item['rank']}  "
                f"kw={item['keyword_hit']}  {item['top1']}"
            )
        return "\n".join(lines)


def load_dataset(path: str | Path) -> list[EvalCase]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"评测集不存在: {p}")
    cases: list[EvalCase] = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        obj = json.loads(line)
        cases.append(
            EvalCase(
                question=obj["question"],
                expected_keywords=obj.get("expected_keywords", []),
                relevant_docs=obj.get("relevant_docs", []),
            )
        )
    return cases


async def run_evaluation(dataset_path: str | Path, campus_id: str | None = None) -> EvalReport:
    cases = load_dataset(dataset_path)
    async with SessionFactory() as db:
        if campus_id:
            cid = uuid.UUID(campus_id)
            campus = (
                await db.execute(select(Campus).where(Campus.id == cid))
            ).scalar_one_or_none()
            if campus is None:
                raise RuntimeError("校区不存在")
            sid = campus.school_id
        else:
            campus = (await db.execute(select(Campus).order_by(Campus.sort_order))).scalars().first()
            if campus is None:
                raise RuntimeError("没有可用校区，请先执行 seed-demo 或创建学校")
            cid, sid = campus.id, campus.school_id

        report = EvalReport(total=len(cases))
        ranks: list[int] = []
        latencies: list[float] = []
        keyword_hits = 0

        for case in cases:
            hits, stats = await retrieve(db, case.question, sid, cid)
            latencies.append(stats.get("latency_ms", 0))
            titles = [h.document_title for h in hits]
            rank = 0
            for i, title in enumerate(titles, start=1):
                if not case.relevant_docs or any(doc in title for doc in case.relevant_docs):
                    rank = i
                    break
            ranks.append(rank)
            if rank == 0:
                report.empty_recall += 1

            joined = "\n".join(h.content for h in hits)
            kw_hit = bool(case.expected_keywords) and all(
                kw in joined for kw in case.expected_keywords
            )
            keyword_hits += int(kw_hit)
            report.details.append(
                {
                    "question": case.question,
                    "rank": rank,
                    "hit": rank > 0,
                    "keyword_hit": kw_hit,
                    "top1": titles[0] if titles else "(无召回)",
                }
            )

        report.recall_at_k = sum(1 for r in ranks if r > 0) / max(len(ranks), 1)
        report.mrr = (
            statistics.mean([1 / r if r else 0 for r in ranks]) if ranks else 0.0
        )
        report.keyword_hit_rate = keyword_hits / max(len(cases), 1)
        report.avg_latency_ms = statistics.mean(latencies) if latencies else 0.0
        return report
