"""RAG 评测：召回率、MRR、关键词命中、拒答准确率与引用命中率。

数据集格式（JSON Lines，字段除 question 外均可选）：
    {"question": "...", "school": "QZTC", "layer": "fact",
     "expected_keywords": ["录取通知书"], "relevant_docs": ["泉州师范学院新生报到指南"],
     "should_abstain": false}

`school` 为空时使用命令行传入的 campus/school；有值时按该校检索，
因此一份数据集可以横跨多所学校，同时验证租户隔离下的召回正确性。
"""

from __future__ import annotations

import json
import statistics
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from sqlalchemy import select

from app.db.session import SessionFactory
from app.models import Campus, School
from app.rag.config import RetrievalConfig
from app.rag.retriever import retrieve

LAYERS = ("fact", "paraphrase", "cross_doc", "abstain", "tail")


@dataclass
class EvalCase:
    question: str
    expected_keywords: list[str] = field(default_factory=list)
    relevant_docs: list[str] = field(default_factory=list)
    school: str = ""
    layer: str = "fact"
    should_abstain: bool = False


@dataclass
class EvalReport:
    total: int = 0
    answerable_total: int = 0
    abstain_total: int = 0
    recall_at_k: float = 0.0
    mrr: float = 0.0
    keyword_hit_rate: float = 0.0
    abstain_accuracy: float = 0.0
    citation_hit_rate: float = 0.0
    avg_latency_ms: float = 0.0
    latency_p50_ms: float = 0.0
    latency_p95_ms: float = 0.0
    empty_recall: int = 0
    by_layer: dict[str, dict] = field(default_factory=dict)
    config: str = "default"
    details: list[dict] = field(default_factory=list)

    def to_text(self) -> str:
        lines = [
            "================ RAG 评测报告 ================",
            f"配置          : {self.config}",
            f"样本数        : {self.total}（可回答 {self.answerable_total} / 应拒答 {self.abstain_total}）",
            f"Recall@K      : {self.recall_at_k:.2%}（answerable 分母）",
            f"MRR           : {self.mrr:.3f}（answerable 分母）",
            f"关键词命中率  : {self.keyword_hit_rate:.2%}",
            f"拒答准确率    : {self.abstain_accuracy:.2%}",
            f"引用命中率    : {self.citation_hit_rate:.2%}（可回答且有期望文档）",
            f"检索耗时      : avg={self.avg_latency_ms:.0f}ms p50={self.latency_p50_ms:.0f}ms p95={self.latency_p95_ms:.0f}ms",
            f"零召回样本    : {self.empty_recall}",
            "----------------------------------------------",
        ]
        for layer, stat in self.by_layer.items():
            lines.append(
                f"[{layer:<10}] n={stat['n']:<3} recall={stat['recall']:.0%} "
                f"kw={stat['keyword']:.0%} abstain={stat['abstain']:.0%}"
            )
        lines.append("----------------------------------------------")
        for item in self.details:
            flag = "PASS" if item["hit"] else "FAIL"
            lines.append(
                f"[{flag}] {item['question'][:28]:<30} {item['layer']:<10} "
                f"rank={item['rank']} kw={item['keyword_hit']} top1={item['top1'][:20]}"
            )
        return "\n".join(lines)

    def to_dict(self) -> dict:
        return asdict(self)


def _percentile(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * ratio))))
    return float(ordered[index])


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
                school=obj.get("school", ""),
                layer=obj.get("layer", "fact"),
                should_abstain=bool(obj.get("should_abstain", False)),
            )
        )
    return cases


async def _resolve_schools(
    db, cases: list[EvalCase], default_school_id: uuid.UUID,
) -> dict[str, tuple[uuid.UUID, uuid.UUID | None]]:
    """返回 学校代码 → (school_id, 主校区 id)。

    题目带 school 时必须在**该校自己的校区**内检索，否则 campus 过滤会过滤掉全部切片，
    指标会假性为零（这是跨校评测集最容易踩的坑）。
    """
    codes = {c.school.upper() for c in cases if c.school}
    mapping: dict[str, tuple[uuid.UUID, uuid.UUID | None]] = {}
    if not codes:
        return mapping

    schools = (
        await db.execute(select(School).where(School.code.in_(codes)))
    ).scalars().all()
    for school in schools:
        campus = (
            await db.execute(
                select(Campus).where(Campus.school_id == school.id).order_by(Campus.is_main.desc())
            )
        ).scalars().first()
        mapping[school.code.upper()] = (school.id, campus.id if campus else None)
    return mapping


async def run_evaluation(
    dataset_path: str | Path,
    campus_id: str | None = None,
    *,
    config: RetrievalConfig | None = None,
) -> EvalReport:
    cases = load_dataset(dataset_path)
    async with SessionFactory() as db:
        if campus_id:
            cid = uuid.UUID(campus_id)
            campus = (await db.execute(select(Campus).where(Campus.id == cid))).scalar_one_or_none()
            if campus is None:
                raise RuntimeError("校区不存在")
            sid = campus.school_id
        else:
            campus = (await db.execute(select(Campus).order_by(Campus.sort_order))).scalars().first()
            if campus is None:
                raise RuntimeError("没有可用校区，请先执行 seed-demo 或创建学校")
            cid, sid = campus.id, campus.school_id

        school_map = await _resolve_schools(db, cases, sid)
        report = EvalReport(total=len(cases), config=config.label() if config else "default")

        ranks: list[int] = []  # 只统计可回答样本，避免拒答题的 rank=0 拉低召回
        latencies: list[float] = []
        keyword_hits = 0
        keyword_total = 0
        citation_hits = 0
        citation_total = 0
        abstain_total = 0
        abstain_correct = 0
        layer_stats: dict[str, dict] = {}

        for case in cases:
            if case.school:
                target_sid, target_cid = school_map.get(case.school.upper(), (sid, cid))
            else:
                target_sid, target_cid = sid, cid
            hits, stats = await retrieve(db, case.question, target_sid, target_cid, config=config)
            latency_ms = float(stats.get("latency_ms", 0))
            latencies.append(latency_ms)

            titles = [h.document_title for h in hits]
            rank = 0
            if not case.should_abstain:
                for i, title in enumerate(titles, start=1):
                    if not case.relevant_docs or any(doc in title for doc in case.relevant_docs):
                        rank = i
                        break
                if rank == 0:
                    report.empty_recall += 1
                ranks.append(rank)

            joined = "\n".join(h.content for h in hits)
            # 只有标注了关键词的样本才参与命中率统计；
            # 跨文档题只标 relevant_docs，若按失败计会把指标拉低成假象。
            if case.expected_keywords:
                kw_hit = all(kw in joined for kw in case.expected_keywords)
                keyword_total += 1
                keyword_hits += int(kw_hit)
            else:
                kw_hit = True

            # 引用命中只在「可回答且有期望文档」的样本上统计
            cite_hit = False
            if not case.should_abstain and case.relevant_docs:
                citation_total += 1
                cite_hit = any(
                    any(doc in t for doc in case.relevant_docs) for t in titles[:3]
                )
                citation_hits += int(cite_hit)

            if case.should_abstain:
                abstain_total += 1
                abstain_correct += int(len(hits) == 0)

            bucket = layer_stats.setdefault(
                case.layer,
                {
                    "n": 0, "answerable_n": 0, "hit": 0, "kw": 0, "kw_n": 0,
                    "abstain_n": 0, "abstain_ok": 0,
                },
            )
            bucket["n"] += 1
            if not case.should_abstain:
                bucket["answerable_n"] += 1
                bucket["hit"] += int(rank > 0)
            if case.expected_keywords:
                bucket["kw"] += int(kw_hit)
                bucket["kw_n"] += 1
            if case.should_abstain:
                bucket["abstain_n"] += 1
                bucket["abstain_ok"] += int(len(hits) == 0)

            report.details.append(
                {
                    "question": case.question,
                    "school": case.school,
                    "layer": case.layer,
                    "rank": rank,
                    "hit": rank > 0 or (case.should_abstain and len(hits) == 0),
                    "keyword_hit": kw_hit,
                    "abstained": len(hits) == 0,
                    "answerable": not case.should_abstain,
                    "latency_ms": round(latency_ms, 2),
                    "top1": titles[0] if titles else "(无召回)",
                }
            )

        report.answerable_total = len(ranks)
        report.abstain_total = abstain_total
        report.recall_at_k = sum(1 for r in ranks if r > 0) / max(len(ranks), 1)
        report.mrr = statistics.mean([1 / r if r else 0 for r in ranks]) if ranks else 0.0
        report.keyword_hit_rate = keyword_hits / max(keyword_total, 1)
        report.citation_hit_rate = citation_hits / max(citation_total, 1)
        report.abstain_accuracy = (
            abstain_correct / abstain_total if abstain_total else 0.0
        )
        report.avg_latency_ms = statistics.mean(latencies) if latencies else 0.0
        report.latency_p50_ms = _percentile(latencies, 0.50)
        report.latency_p95_ms = _percentile(latencies, 0.95)
        report.by_layer = {
            name: {
                "n": s["n"],
                "answerable_n": s["answerable_n"],
                "abstain_n": s["abstain_n"],
                "recall": s["hit"] / max(s["answerable_n"], 1),
                "keyword": s["kw"] / max(s["kw_n"], 1),
                "abstain": (s["abstain_ok"] / s["abstain_n"]) if s["abstain_n"] else 0.0,
            }
            for name, s in layer_stats.items()
        }
        return report
