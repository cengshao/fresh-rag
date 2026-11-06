"""向量缓存：容量上限、LRU 淘汰、按校失效、检索结果一致性。

python 向量后端按 school:campus 缓存整校矩阵，原先只增不减；矩阵乘又是同步
numpy 运算，会阻塞事件循环。这里锁住改造后的四个行为。
"""

from __future__ import annotations

import uuid

import numpy as np
import pytest

from app.core.config import settings
from app.rag.store import PythonVectorStore, _top_k_scores

pytestmark = pytest.mark.asyncio

DIM = 8


def _matrix(rows: int) -> np.ndarray:
    rng = np.random.default_rng(42)
    data = rng.random((rows, DIM), dtype=np.float32)
    norms = np.linalg.norm(data, axis=1, keepdims=True)
    return (data / np.clip(norms, 1e-8, None)).astype(np.float32)


def _ids(n: int) -> list[uuid.UUID]:
    return [uuid.uuid4() for _ in range(n)]


async def test_cache_evicts_beyond_capacity(monkeypatch):
    monkeypatch.setattr(settings, "RAG_VECTOR_CACHE_ENTRIES", 3)
    store = PythonVectorStore()
    for i in range(10):
        store._remember(f"school-{i}:*", _ids(1), _matrix(1))

    assert len(store._cache) == 3
    # 最新写入的三条保留
    assert "school-7:*" in store._cache
    assert "school-8:*" in store._cache
    assert "school-9:*" in store._cache
    assert "school-0:*" not in store._cache


async def test_recently_used_entry_survives(monkeypatch):
    """命中即刷新 LRU 位置，最久未用的先被淘汰。"""
    monkeypatch.setattr(settings, "RAG_VECTOR_CACHE_ENTRIES", 2)
    store = PythonVectorStore()
    store._remember("a:*", _ids(1), _matrix(1))
    store._remember("b:*", _ids(1), _matrix(1))

    # 模拟命中 a：让它变成最近使用
    with store._lock:
        store._cache.move_to_end("a:*")

    store._remember("c:*", _ids(1), _matrix(1))
    assert set(store._cache) == {"a:*", "c:*"}, "b 是最久未用的，应被淘汰"


async def test_invalidate_only_clears_that_school(monkeypatch):
    monkeypatch.setattr(settings, "RAG_VECTOR_CACHE_ENTRIES", 16)
    store = PythonVectorStore()
    school_a, school_b = str(uuid.uuid4()), str(uuid.uuid4())
    store._remember(f"{school_a}:*", _ids(1), _matrix(1))
    store._remember(f"{school_a}:campus-1", _ids(1), _matrix(1))
    store._remember(f"{school_b}:*", _ids(1), _matrix(1))

    store.invalidate(uuid.UUID(school_a))

    remaining = set(store._cache)
    assert remaining == {f"{school_b}:*"}
    store.invalidate(None)
    assert store._cache == {}


async def test_top_k_scores_matches_bruteforce():
    ids = _ids(5)
    matrix = _matrix(5)
    q = _matrix(1)[0]

    got = _top_k_scores(ids, matrix, q, 3, None)
    scores = matrix @ q
    order = np.argsort(-scores)[:3]
    assert [g[0] for g in got] == [ids[int(i)] for i in order]
    assert all(abs(g[1] - float(scores[int(i)])) < 1e-6 for g, i in zip(got, order, strict=True))


async def test_top_k_scores_filters_disallowed_ids():
    ids = _ids(5)
    matrix = _matrix(5)
    q = _matrix(1)[0]
    allowed = {str(ids[2])}

    got = _top_k_scores(ids, matrix, q, 3, allowed)
    # 只允许一条时其余分数被压到 -1，允许的那条必然排第一
    assert got[0][0] == ids[2]
