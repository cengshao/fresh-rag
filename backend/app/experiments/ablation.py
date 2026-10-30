"""消融实验：四组检索配置跑同一数据集，结果落盘并可生成 Markdown 表。"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from app.core.logging import get_logger
from app.rag.config import ABLATION_PRESETS, RetrievalConfig
from app.rag.evaluator import run_evaluation

logger = get_logger(__name__)

RESULTS_DIR = Path(__file__).resolve().parents[3] / "results"

LABELS = {
    "B1_vector_only": "B1 纯向量",
    "B2_plus_keyword": "B2 +关键词/RRF",
    "B3_plus_rerank": "B3 +重排",
    "B4_full": "B4 +阈值",
    "B5_plus_abstain": "B5 +可回答性（全开）",
}


THRESHOLD_SWEEP = (0.50, 0.70, 0.85, 0.90)


async def run_ablation(dataset: str, campus_id: str | None = None) -> dict:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    payload: dict = {
        "generated_at": stamp, "dataset": str(dataset),
        "groups": {}, "sweep": {},
    }

    for name, config in ABLATION_PRESETS.items():
        report = await run_evaluation(dataset, campus_id, config=config)
        payload["groups"][name] = report.to_dict()
        logger.info(
            "ablation %s recall=%.3f mrr=%.3f kw=%.3f abstain=%.3f",
            name, report.recall_at_k, report.mrr,
            report.keyword_hit_rate, report.abstain_accuracy,
        )

    # 阈值敏感性：固定"全开"，只调 SCORE_THRESHOLD。
    # 单一相似度阈值能否拒绝「实体相关但事实缺失」的问题，需要这组数据来回答。
    for th in THRESHOLD_SWEEP:
        config = RetrievalConfig(apply_threshold=True, min_score=th)
        report = await run_evaluation(dataset, campus_id, config=config)
        payload["sweep"][f"th={th:.2f}"] = report.to_dict()
        logger.info(
            "sweep th=%.2f recall=%.3f abstain=%.3f returned_avg=%.1f",
            th, report.recall_at_k, report.abstain_accuracy,
            sum(1 for d in report.details if not d["abstained"]) / max(len(report.details), 1),
        )

    out = RESULTS_DIR / f"ablation-{stamp}.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (RESULTS_DIR / "ablation-latest.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return payload


def to_markdown(payload: dict) -> str:
    rows = [
        "| 配置 | n（可回答/应拒答） | Recall@K | MRR | 关键词命中 | 拒答准确率 | 引用命中 | P50 / P95 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, data in payload["groups"].items():
        rows.append(
            f"| {LABELS.get(name, name)} | {data['total']}（{data.get('answerable_total', '-')}/{data.get('abstain_total', '-')}） | "
            f"{data['recall_at_k']:.1%} | {data['mrr']:.3f} | "
            f"{data['keyword_hit_rate']:.1%} | {data['abstain_accuracy']:.1%} | "
            f"{data['citation_hit_rate']:.1%} | "
            f"{data.get('latency_p50_ms', data['avg_latency_ms']):.0f} / "
            f"{data.get('latency_p95_ms', data['avg_latency_ms']):.0f} ms |"
        )

    rows.append("")
    rows.append("分层明细（Recall / 关键词命中 / 拒答）：")
    rows.append("")
    rows.append("| 配置 | 层 | n | Recall | 关键词 | 拒答 |")
    rows.append("| --- | --- | --- | --- | --- | --- |")
    for name, data in payload["groups"].items():
        for layer, stat in data["by_layer"].items():
            rows.append(
                f"| {LABELS.get(name, name)} | {layer} | {stat['n']} | "
                f"{stat['recall']:.0%} | {stat['keyword']:.0%} | {stat['abstain']:.0%} |"
            )

    if payload.get("sweep"):
        rows.append("")
        rows.append("阈值敏感性（全开配置，仅调 SCORE_THRESHOLD）：")
        rows.append("")
        rows.append("| 阈值 | Recall@K | 拒答准确率 | 引用命中 | 平均耗时 |")
        rows.append("| --- | --- | --- | --- | --- |")
        for name, data in payload["sweep"].items():
            rows.append(
                f"| {name} | {data['recall_at_k']:.1%} | {data['abstain_accuracy']:.1%} | "
                f"{data['citation_hit_rate']:.1%} | {data['avg_latency_ms']:.0f} ms |"
            )
    return "\n".join(rows)


def load_latest() -> dict:
    path = RESULTS_DIR / "ablation-latest.json"
    if not path.exists():
        raise FileNotFoundError("还没有实验结果，请先运行 experiment ablation")
    return json.loads(path.read_text(encoding="utf-8"))
