"""混合检索：向量召回 + 关键词召回，RRF 融合后重排。"""

from __future__ import annotations

import time
import uuid
from collections import Counter

from sqlalchemy import case, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.models import KbChunk, KbDocument, School
from app.rag.answerability import judge_answerability
from app.rag.config import RetrievalConfig
from app.rag.provider import embed_texts, tokenize
from app.rag.reranker import RankedHit, above_threshold, rerank
from app.rag.store import get_vector_store

logger = get_logger(__name__)

RRF_K = 60


async def _school_name(db: AsyncSession, school_id: uuid.UUID) -> str:
    row = await db.execute(select(School.name).where(School.id == school_id))
    return row.scalar_one_or_none() or ""


async def _vector_recall(
    db: AsyncSession,
    school_id: uuid.UUID,
    campus_id: uuid.UUID | None,
    query: str,
    top_k: int,
) -> list[tuple[uuid.UUID, float]]:
    vectors = await embed_texts([query])
    if not vectors:
        return []
    return await get_vector_store().search(
        db, vectors[0], top_k, school_id=school_id, campus_id=campus_id
    )


def _query_terms(query: str, limit: int = 8) -> list[str]:
    tokens = [t for t in tokenize(query) if len(t) >= 2]
    if not tokens:
        return []
    counter = Counter(tokens)
    return [t for t, _ in counter.most_common(limit)]


def _escape_like(term: str) -> str:
    """把用户输入里的 LIKE 通配符转义掉，避免 `%` 变成「匹配一切」。"""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def _keyword_recall(
    db: AsyncSession,
    school_id: uuid.UUID,
    campus_id: uuid.UUID | None,
    query: str,
    top_k: int,
) -> list[tuple[uuid.UUID, float]]:
    terms = _query_terms(query)
    stmt = (
        select(KbChunk.id, KbChunk.content, KbChunk.heading)
        .join(KbDocument, KbDocument.id == KbChunk.document_id)
        .where(
            KbChunk.school_id == school_id,
            KbChunk.is_enabled.is_(True),
            KbDocument.is_enabled.is_(True),
            KbDocument.status == "ready",
        )
    )
    if campus_id is not None:
        stmt = stmt.where(KbChunk.campus_id == campus_id)

    if terms:
        conds = [
            KbChunk.content.ilike(f"%{_escape_like(t)}%", escape="\\") for t in terms
        ]
        stmt = stmt.where(or_(*conds))
        # 命中词数多的优先：必须在 SQL 里先排序再截断，否则取到的是物理顺序的前 N 条，
        # 语料一多，真正相关的片段根本进不了候选池。
        stmt = stmt.order_by(
            sum(case((cond, 1), else_=0) for cond in conds).desc(),
            KbChunk.created_at.desc(),
            KbChunk.id,
        )
    else:
        stmt = stmt.order_by(KbChunk.created_at.desc(), KbChunk.id)

    rows = (
        await db.execute(stmt.limit(max(1, settings.RETRIEVE_KEYWORD_CANDIDATES)))
    ).all()

    # query 只分词一次：候选池放宽到 1000 后，逐条重算 query tokens 会放大 CPU
    q_tokens = set(tokenize(query))
    scored: list[tuple[uuid.UUID, float]] = []
    for chunk_id, content, heading in rows:
        body = f"{heading} {content}"
        tokens = set(tokenize(body))
        coverage = len(q_tokens & tokens) / len(q_tokens) if q_tokens else 0.0
        # 词面覆盖率 + 词频密度，近似 BM25 的排序效果
        density = sum(content.count(t) for t in terms) / max(len(content) / 200, 1)
        score = coverage * 0.75 + min(density / 10, 0.25)
        if score > 0:
            scored.append((chunk_id, round(score, 4)))
    scored.sort(key=lambda x: -x[1])
    return scored[:top_k]


def _rrf(vector_hits, keyword_hits) -> dict[uuid.UUID, float]:
    scores: dict[uuid.UUID, float] = {}
    for rank, (chunk_id, _) in enumerate(vector_hits):
        scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank + 1)
    for rank, (chunk_id, _) in enumerate(keyword_hits):
        scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank + 1)
    return scores


async def retrieve(
    db: AsyncSession,
    query: str,
    school_id: uuid.UUID,
    campus_id: uuid.UUID | None = None,
    *,
    top_k: int | None = None,
    rerank_top_n: int | None = None,
    apply_threshold: bool = True,
    config: RetrievalConfig | None = None,
) -> tuple[list[RankedHit], dict]:
    """混合检索。

    `config` 用于消融实验；为 None 时退回既有参数（等价于全开），
    保证既有调用方与测试行为不变。
    """
    start = time.perf_counter()
    min_score: float | None = None
    if config is not None:
        top_k = config.top_k or top_k
        apply_threshold = config.apply_threshold
        use_keyword = config.use_keyword
        use_rerank = config.use_rerank
        use_abstain = config.use_abstain
        min_score = config.min_score
    else:
        use_keyword = True
        use_rerank = True
        use_abstain = settings.RAG_ABSTAIN_ENABLED

    top_k = top_k or settings.RETRIEVE_VECTOR_TOP_K
    query = query.strip()

    vector_hits = await _vector_recall(db, school_id, campus_id, query, top_k)
    keyword_hits = (
        await _keyword_recall(db, school_id, campus_id, query, settings.RETRIEVE_KEYWORD_TOP_K)
        if use_keyword
        else []
    )
    fused = _rrf(vector_hits, keyword_hits)

    if not fused:
        return [], {
            "vector_hits": len(vector_hits), "keyword_hits": len(keyword_hits),
            "fused": 0, "latency_ms": int((time.perf_counter() - start) * 1000),
        }

    chunk_ids = list(fused.keys())
    rows = (
        await db.execute(
            select(KbChunk, KbDocument.title)
            .join(KbDocument, KbDocument.id == KbChunk.document_id)
            .where(
                KbChunk.id.in_(chunk_ids),
                KbChunk.is_enabled.is_(True),
                KbDocument.is_enabled.is_(True),
                KbDocument.status == "ready",
            )
        )
    ).all()
    meta = {chunk.id: (chunk, title) for chunk, title in rows}
    vec_map = dict(vector_hits)
    kw_map = dict(keyword_hits)

    hits: list[RankedHit] = []
    for chunk_id, rrf_score in fused.items():
        found = meta.get(chunk_id)
        if not found:
            continue
        chunk, title = found
        hits.append(
            RankedHit(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                document_title=title,
                content=chunk.content,
                heading=chunk.heading,
                page_no=chunk.page_no,
                vector_score=vec_map.get(chunk_id, 0.0),
                keyword_score=kw_map.get(chunk_id, 0.0),
                rrf_score=rrf_score,
            )
        )

    hits.sort(key=lambda h: -h.rrf_score)
    ranked = rerank(query, hits, rerank_top_n) if use_rerank else hits[: (rerank_top_n or len(hits))]
    filtered = above_threshold(ranked, min_score) if apply_threshold else ranked

    # 消融实验只衡量检索本身，不走端到端拒答；线上路径（config=None）按配置启用
    abstain = None
    before_abstain = len(filtered)
    if use_abstain:
        abstain = judge_answerability(
            query, filtered, school_name=await _school_name(db, school_id)
        )
        if not abstain.answerable:
            filtered = []

    stats = {
        "vector_hits": len(vector_hits),
        "keyword_hits": len(keyword_hits),
        "fused": len(fused),
        "returned": len(filtered),
        "returned_before_abstain": before_abstain,
        "abstain": abstain.as_dict() if abstain else None,
        "latency_ms": int((time.perf_counter() - start) * 1000),
        "config": config.label() if config else "default",
    }
    logger.info("检索完成 query=%s stats=%s", query[:40], stats)
    return filtered, stats
