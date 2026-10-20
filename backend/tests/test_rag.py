"""RAG 单元测试：切块、特征哈希、重排与评测。"""

from __future__ import annotations

import math

import pytest

from app.rag.loader import Block, clean_text
from app.rag.provider import MockProvider, tokenize
from app.rag.reranker import RankedHit, above_threshold, lexical_overlap, rerank
from app.rag.splitter import split_blocks




def test_clean_text_removes_page_noise():
    raw = "第一页\n\n正文内容在这里\n第 2 页\n共 10 页\n  多余   空格"
    cleaned = clean_text(raw)
    assert "第 2 页" not in cleaned
    assert "正文内容在这里" in cleaned
    assert "多余 空格" in cleaned


def test_splitter_keeps_heading_and_page():
    blocks = [
        Block(text="## 报到时间\n报到时间为 9 月 5 日至 7 日。" * 4, heading="报到时间", page_no=2),
        Block(text="## 材料准备\n" + "录取通知书、身份证复印件。" * 20, heading="材料准备", page_no=3),
    ]
    chunks = split_blocks(blocks, size=200, overlap=40)
    assert len(chunks) >= 2
    assert any(c.heading == "报到时间" for c in chunks)
    assert all(c.tokens > 0 for c in chunks)
    assert all(len(c.content) <= 400 for c in chunks)


def test_splitter_overlap_present():
    text = "这是一句用于测试的句子。" * 60
    chunks = split_blocks([Block(text=text, heading="t")], size=120, overlap=30)
    assert len(chunks) > 1


def test_tokenize_handles_chinese_and_english():
    tokens = tokenize("报到需要带哪些材料？PDF 文件")
    assert "报到" in tokens
    assert any(t.lower() == "pdf" for t in tokens)


async def test_mock_embedding_is_normalized_and_deterministic():
    provider = MockProvider()
    vectors = await provider.embed(["报到需要带哪些材料", "宿舍可以调换吗"])
    assert len(vectors) == 2
    for vec in vectors:
        norm = math.sqrt(sum(v * v for v in vec))
        assert abs(norm - 1.0) < 1e-5

    again = await provider.embed(["报到需要带哪些材料"])
    assert again[0] == vectors[0]


async def test_mock_embedding_similarity_prefers_related_text():
    provider = MockProvider()
    query, related, unrelated = await provider.embed(
        ["报到需要带哪些材料", "报到需携带录取通知书与身份证复印件", "宿舍热水供应时间为 17:30 至 23:30"]
    )
    dot_related = sum(a * b for a, b in zip(query, related, strict=False))
    dot_unrelated = sum(a * b for a, b in zip(query, unrelated, strict=False))
    assert dot_related > dot_unrelated


def test_lexical_overlap():
    assert lexical_overlap("报到材料", "报到需要带哪些材料") > 0
    assert lexical_overlap("报到材料", "宿舍热水") < 0.2


def test_rerank_orders_by_relevance():
    hits = [
        RankedHit(
            chunk_id=1, document_id=1, document_title="A",
            content="宿舍热水供应时间为 17:30 至 23:30", heading="", page_no=0,
            vector_score=0.9, keyword_score=0.1, rrf_score=0.02,
        ),
        RankedHit(
            chunk_id=2, document_id=1, document_title="B",
            content="报到需要携带录取通知书、身份证原件及复印件", heading="材料准备", page_no=0,
            vector_score=0.5, keyword_score=0.8, rrf_score=0.02,
        ),
    ]
    ranked = rerank("报到需要带哪些材料", hits, top_n=2)
    assert ranked[0].chunk_id == 2
    assert ranked[0].rerank_score > 0


def test_threshold_filters_weak_hits():
    hits = [
        RankedHit(chunk_id=1, document_id=1, document_title="x", content="无关内容", heading="",
                  page_no=0, rerank_score=0.02),
        RankedHit(chunk_id=2, document_id=1, document_title="y", content="相关内容", heading="",
                  page_no=0, rerank_score=0.7),
    ]
    kept = above_threshold(hits, 0.18)
    assert len(kept) == 1 and kept[0].chunk_id == 2
