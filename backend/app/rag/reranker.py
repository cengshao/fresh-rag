"""重排与相关性阈值：无需外部 rerank 服务也能过滤明显不相关内容。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.core.config import settings
from app.rag.provider import tokenize


@dataclass
class RankedHit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    content: str
    heading: str
    page_no: int
    vector_score: float = 0.0
    keyword_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float = 0.0


def lexical_overlap(query: str, text: str) -> float:
    q = set(tokenize(query))
    if not q:
        return 0.0
    t = set(tokenize(text))
    if not t:
        return 0.0
    return len(q & t) / len(q)


def rerank(query: str, hits: list[RankedHit], top_n: int | None = None) -> list[RankedHit]:
    top_n = top_n or settings.RERANK_TOP_N
    if not hits:
        return []
    max_vec = max((h.vector_score for h in hits), default=0.0) or 1.0
    for hit in hits:
        lex = lexical_overlap(query, f"{hit.heading} {hit.content}")
        vec = max(hit.vector_score, 0.0) / max_vec
        kw = min(hit.keyword_score, 1.0)
        # 语义、词面、关键词三路加权；标题命中额外加成
        score = 0.45 * vec + 0.4 * lex + 0.15 * kw
        if hit.heading and lexical_overlap(query, hit.heading) > 0.35:
            score += 0.08
        hit.rerank_score = round(min(score, 1.0), 4)
    ordered = sorted(hits, key=lambda h: (-h.rerank_score, -h.rrf_score))
    return ordered[:top_n]


def above_threshold(hits: list[RankedHit], threshold: float | None = None) -> list[RankedHit]:
    th = settings.SCORE_THRESHOLD if threshold is None else threshold
    return [h for h in hits if h.rerank_score >= th]
