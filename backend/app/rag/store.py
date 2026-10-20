"""向量存储抽象：生产用 pgvector，本地 SQLite 用进程内 numpy 检索。

设计取舍：业务表与向量表分离，pgvector 表由原生 DDL 管理，避免 ORM 方言耦合；
Python 后端复用同一份 chunk 表，把向量序列化在 embedding_json 里，并用进程内缓存避免每次全表加载。
"""

from __future__ import annotations

import json
import threading
import uuid
from typing import Protocol, Sequence

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

VECTOR_TABLE = "rag_vectors"


class VectorStore(Protocol):
    async def init_schema(self, conn) -> None: ...

    async def upsert(
        self,
        db: AsyncSession,
        chunk_id: uuid.UUID,
        campus_id: uuid.UUID,
        document_id: uuid.UUID,
        embedding: Sequence[float],
    ) -> None: ...

    async def delete_document(self, db: AsyncSession, document_id: uuid.UUID) -> None: ...

    async def search(
        self,
        db: AsyncSession,
        campus_id: uuid.UUID,
        embedding: Sequence[float],
        top_k: int,
        chunk_ids: list[uuid.UUID] | None = None,
    ) -> list[tuple[uuid.UUID, float]]: ...

    def invalidate(self, campus_id: uuid.UUID | None = None) -> None: ...


def _to_pg_vector(vec: Sequence[float]) -> str:
    return "[" + ",".join(f"{float(x):.6f}" for x in vec) + "]"


class PgVectorStore:
    """PostgreSQL + pgvector，HNSW 索引，余弦距离。"""

    async def init_schema(self, conn) -> None:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.execute(
            text(
                f"""
                CREATE TABLE IF NOT EXISTS {VECTOR_TABLE} (
                    chunk_id UUID PRIMARY KEY,
                    campus_id UUID NOT NULL,
                    document_id UUID NOT NULL,
                    embedding vector({settings.EMBEDDING_DIM}) NOT NULL
                )
                """
            )
        )
        await conn.execute(
            text(f"CREATE INDEX IF NOT EXISTS ix_{VECTOR_TABLE}_campus ON {VECTOR_TABLE} (campus_id)")
        )
        await conn.execute(
            text(f"CREATE INDEX IF NOT EXISTS ix_{VECTOR_TABLE}_doc ON {VECTOR_TABLE} (document_id)")
        )
        await conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS ix_{VECTOR_TABLE}_hnsw ON {VECTOR_TABLE} "
                f"USING hnsw (embedding vector_cosine_ops) WITH (m=16, ef_construction=64)"
            )
        )
        logger.info("pgvector 向量表就绪，维度=%s", settings.EMBEDDING_DIM)

    async def upsert(self, db, chunk_id, campus_id, document_id, embedding) -> None:
        await db.execute(
            text(
                f"""
                INSERT INTO {VECTOR_TABLE} (chunk_id, campus_id, document_id, embedding)
                VALUES (:chunk_id, :campus_id, :document_id, CAST(:embedding AS vector))
                ON CONFLICT (chunk_id) DO UPDATE SET embedding = EXCLUDED.embedding
                """
            ),
            {
                "chunk_id": str(chunk_id),
                "campus_id": str(campus_id),
                "document_id": str(document_id),
                "embedding": _to_pg_vector(embedding),
            },
        )

    async def delete_document(self, db, document_id) -> None:
        await db.execute(
            text(f"DELETE FROM {VECTOR_TABLE} WHERE document_id = :doc"), {"doc": str(document_id)}
        )

    async def search(self, db, campus_id, embedding, top_k, chunk_ids=None):
        params = {
            "campus_id": str(campus_id),
            "embedding": _to_pg_vector(embedding),
            "k": top_k,
        }
        filter_sql = ""
        if chunk_ids:
            filter_sql = " AND chunk_id = ANY(:ids)"
            params["ids"] = [str(c) for c in chunk_ids]
        await db.execute(text("SET LOCAL hnsw.ef_search = 40"))
        rows = await db.execute(
            text(
                f"""
                SELECT chunk_id, 1 - (embedding <=> CAST(:embedding AS vector)) AS score
                FROM {VECTOR_TABLE}
                WHERE campus_id = :campus_id{filter_sql}
                ORDER BY embedding <=> CAST(:embedding AS vector)
                LIMIT :k
                """
            ),
            params,
        )
        return [(uuid.UUID(str(r[0])), float(r[1])) for r in rows.all()]

    def invalidate(self, campus_id=None) -> None:  # pgvector 无需进程内缓存
        return None


class PythonVectorStore:
    """SQLite/无 pgvector 环境：一次性载入向量矩阵，numpy 暴力检索。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[list[uuid.UUID], np.ndarray]] = {}

    async def init_schema(self, conn) -> None:
        return None

    async def upsert(self, db, chunk_id, campus_id, document_id, embedding) -> None:
        # 向量随 chunk 一起写入业务表，由 indexer 负责
        self.invalidate(campus_id)

    async def delete_document(self, db, document_id) -> None:
        self._cache.clear()

    async def _load(self, db: AsyncSession, campus_id: uuid.UUID):
        key = str(campus_id)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        from app.models import KbChunk, KbDocument

        rows = await db.execute(
            select(KbChunk.id, KbChunk.embedding_json)
            .join(KbDocument, KbDocument.id == KbChunk.document_id)
            .where(
                KbChunk.campus_id == campus_id,
                KbChunk.is_enabled.is_(True),
                KbChunk.embedding_json.is_not(None),
                KbDocument.is_enabled.is_(True),
                KbDocument.status == "ready",
            )
        )
        ids: list[uuid.UUID] = []
        vectors: list[list[float]] = []
        for chunk_id, raw in rows.all():
            try:
                vec = json.loads(raw)
            except (TypeError, ValueError):
                continue
            ids.append(chunk_id)
            vectors.append(vec)
        matrix = (
            np.asarray(vectors, dtype=np.float32)
            if vectors
            else np.zeros((0, settings.EMBEDDING_DIM), dtype=np.float32)
        )
        norms = np.linalg.norm(matrix, axis=1, keepdims=True) if len(matrix) else None
        if norms is not None:
            matrix = matrix / np.clip(norms, 1e-8, None)
        with self._lock:
            self._cache[key] = (ids, matrix)
        logger.info("载入向量缓存 campus=%s chunks=%s", campus_id, len(ids))
        return ids, matrix

    async def search(self, db, campus_id, embedding, top_k, chunk_ids=None):
        ids, matrix = await self._load(db, campus_id)
        if not ids or not len(matrix):
            return []
        q = np.asarray(embedding, dtype=np.float32)
        q = q / max(float(np.linalg.norm(q)), 1e-8)
        scores = matrix @ q
        if chunk_ids:
            allowed = {str(c) for c in chunk_ids}
            mask = np.array([str(i) in allowed for i in ids])
            scores = np.where(mask, scores, -1.0)
        k = min(top_k, len(ids))
        idx = np.argpartition(-scores, k - 1)[:k]
        idx = idx[np.argsort(-scores[idx])]
        return [(ids[int(i)], float(scores[int(i)])) for i in idx]

    def invalidate(self, campus_id=None) -> None:
        with self._lock:
            if campus_id is None:
                self._cache.clear()
            else:
                self._cache.pop(str(campus_id), None)


_store: VectorStore | None = None


def get_vector_store() -> VectorStore:
    global _store
    if _store is None:
        _store = PgVectorStore() if settings.vector_backend == "pgvector" else PythonVectorStore()
        logger.info("向量后端: %s", settings.vector_backend)
    return _store
