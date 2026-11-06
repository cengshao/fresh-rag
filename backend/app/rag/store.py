"""向量存储抽象：生产用 pgvector，本地 SQLite 用进程内 numpy 检索。

设计取舍：业务表与向量表分离，pgvector 表由原生 DDL 管理，避免 ORM 方言耦合；
Python 后端复用同一份 chunk 表，把向量序列化在 embedding_json 里，并用进程内缓存避免每次全表加载。

多校注意：向量表冗余 ``school_id``，检索时必须先在 SQL 层按学校过滤再按距离排序，
否则会出现「排序完成才发现是别校数据」导致召回为空。
"""

from __future__ import annotations

import asyncio
import json
import threading
import uuid
from collections import OrderedDict
from collections.abc import Sequence
from typing import Protocol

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
        school_id: uuid.UUID,
        campus_id: uuid.UUID,
        document_id: uuid.UUID,
        embedding: Sequence[float],
    ) -> None: ...

    async def upsert_many(self, db: AsyncSession, rows: list[tuple]) -> None: ...

    async def delete_document(self, db: AsyncSession, document_id: uuid.UUID) -> None: ...

    async def search(
        self,
        db: AsyncSession,
        embedding: Sequence[float],
        top_k: int,
        *,
        school_id: uuid.UUID,
        campus_id: uuid.UUID | None = None,
        chunk_ids: list[uuid.UUID] | None = None,
    ) -> list[tuple[uuid.UUID, float]]: ...

    def invalidate(self, school_id: uuid.UUID | None = None) -> None: ...


def _to_pg_vector(vec: Sequence[float]) -> str:
    return "[" + ",".join(f"{float(x):.6f}" for x in vec) + "]"


def _ef_search_value(top_k: int) -> int:
    """ef_search 必须 >= 实际取的 k，否则 HNSW 会静默召回不足。

    原实现写死 40，一旦有人把 RETRIEVE_VECTOR_TOP_K 调到 40 以上就会漏召回。
    """
    value = max(int(top_k) * 2, 40)
    if settings.RAG_HNSW_EF_SEARCH > 0:
        value = max(value, int(settings.RAG_HNSW_EF_SEARCH))
    return min(value, 1000)


class PgVectorStore:
    """PostgreSQL + pgvector，HNSW 索引，余弦距离。"""

    async def init_schema(self, conn) -> None:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.execute(
            text(
                f"""
                CREATE TABLE IF NOT EXISTS {VECTOR_TABLE} (
                    chunk_id UUID PRIMARY KEY,
                    school_id UUID NOT NULL,
                    campus_id UUID NOT NULL,
                    document_id UUID NOT NULL,
                    embedding vector({settings.EMBEDDING_DIM}) NOT NULL
                )
                """
            )
        )
        # 兼容旧库：缺列时补上（新库 CREATE TABLE 已包含）
        await conn.execute(
            text(f"ALTER TABLE {VECTOR_TABLE} ADD COLUMN IF NOT EXISTS school_id UUID")
        )
        for col in ("school_id", "campus_id", "document_id"):
            await conn.execute(
                text(f"CREATE INDEX IF NOT EXISTS ix_{VECTOR_TABLE}_{col} ON {VECTOR_TABLE} ({col})")
            )
        await conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS ix_{VECTOR_TABLE}_hnsw ON {VECTOR_TABLE} "
                f"USING hnsw (embedding vector_cosine_ops) WITH (m=16, ef_construction=64)"
            )
        )

        # 换 embedding 模型后维度会变：`CREATE TABLE IF NOT EXISTS` 不会改列类型，
        # upsert 必然报维度不匹配，HNSW 索引也仍建在旧维度上。
        #
        # 注意：这里必须用 SAVEPOINT 包住。PostgreSQL 中一条语句报错会让整个事务进入
        # aborted 状态，外层即使 except 掉，最后的 COMMIT 也会变成 ROLLBACK——
        # 之前就是因此把上面的 CREATE TABLE 一起回滚掉，导致 rag_vectors 根本不存在。
        try:
            async with conn.begin_nested():
                current = (
                    await conn.execute(
                        text(
                            "SELECT atttypmod FROM pg_attribute "
                            "WHERE attrelid = to_regclass(:t) AND attname = 'embedding'"
                        ),
                        {"t": VECTOR_TABLE},
                    )
                ).scalar()
            if current and int(current) != int(settings.EMBEDDING_DIM):
                logger.error(
                    "向量维度不一致：库中=%s 配置=%s。请执行 "
                    "`ALTER TABLE %s ALTER COLUMN embedding TYPE vector(%s);` 后重建索引，"
                    "否则检索会失败。",
                    int(current), settings.EMBEDDING_DIM, VECTOR_TABLE, settings.EMBEDDING_DIM,
                )
        except Exception as exc:  # noqa: BLE001 - 校验失败不应阻断启动
            logger.warning("向量维度自检跳过：%s", exc)

        logger.info("pgvector 向量表就绪，维度=%s", settings.EMBEDDING_DIM)

    async def upsert(self, db, chunk_id, school_id, campus_id, document_id, embedding) -> None:
        await self.upsert_many(
            db, [(chunk_id, school_id, campus_id, document_id, embedding)]
        )

    async def upsert_many(self, db, rows: list[tuple]) -> None:
        if not rows:
            return
        params = [
            {
                "chunk_id": str(chunk_id),
                "school_id": str(school_id),
                "campus_id": str(campus_id),
                "document_id": str(document_id),
                "embedding": _to_pg_vector(embedding),
            }
            for chunk_id, school_id, campus_id, document_id, embedding in rows
        ]
        await db.execute(
            text(
                f"""
                INSERT INTO {VECTOR_TABLE} (chunk_id, school_id, campus_id, document_id, embedding)
                VALUES (:chunk_id, :school_id, :campus_id, :document_id, CAST(:embedding AS vector))
                ON CONFLICT (chunk_id) DO UPDATE SET embedding = EXCLUDED.embedding
                """
            ),
            params,
        )

    async def delete_document(self, db, document_id) -> None:
        await db.execute(
            text(f"DELETE FROM {VECTOR_TABLE} WHERE document_id = :doc"), {"doc": str(document_id)}
        )

    async def search(self, db, embedding, top_k, *, school_id, campus_id=None, chunk_ids=None):
        params = {
            "school_id": str(school_id),
            "embedding": _to_pg_vector(embedding),
            "k": top_k,
        }
        filter_sql = ""
        if campus_id is not None:
            filter_sql += " AND campus_id = :campus_id"
            params["campus_id"] = str(campus_id)
        if chunk_ids:
            filter_sql += " AND chunk_id = ANY(:ids)"
            params["ids"] = [str(c) for c in chunk_ids]
        ef_search = _ef_search_value(top_k)
        # SET 不接受绑定参数，只能拼字符串；值已经过 int() 与上下界夹取
        await db.execute(text(f"SET LOCAL hnsw.ef_search = {ef_search}"))
        rows = await db.execute(
            text(
                f"""
                SELECT chunk_id, 1 - (embedding <=> CAST(:embedding AS vector)) AS score
                FROM {VECTOR_TABLE}
                WHERE school_id = :school_id{filter_sql}
                ORDER BY embedding <=> CAST(:embedding AS vector)
                LIMIT :k
                """
            ),
            params,
        )
        return [(uuid.UUID(str(r[0])), float(r[1])) for r in rows.all()]

    def invalidate(self, school_id=None) -> None:  # pgvector 无需进程内缓存
        return None


class PythonVectorStore:
    """SQLite/无 pgvector 环境：一次性载入向量矩阵，numpy 暴力检索。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # 按 school:campus 缓存整校向量矩阵；无上限时校/校区一多就只增不减
        self._cache: OrderedDict[str, tuple[list[uuid.UUID], np.ndarray]] = OrderedDict()

    async def init_schema(self, conn) -> None:
        return None

    async def upsert(self, db, chunk_id, school_id, campus_id, document_id, embedding) -> None:
        # 向量随 chunk 一起写入业务表，由 indexer 负责
        self.invalidate(school_id)

    async def upsert_many(self, db, rows: list[tuple]) -> None:
        # SQLite 模式向量存在 KbChunk.embedding_json，批次结束统一失效即可
        if rows:
            self.invalidate(rows[0][1])

    async def delete_document(self, db, document_id) -> None:
        with self._lock:
            self._cache.clear()

    async def _load(self, db: AsyncSession, school_id: uuid.UUID, campus_id: uuid.UUID | None):
        key = f"{school_id}:{campus_id or '*'}"
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
                return cached
        from app.models import KbChunk, KbDocument

        stmt = (
            select(KbChunk.id, KbChunk.embedding_json)
            .join(KbDocument, KbDocument.id == KbChunk.document_id)
            .where(
                KbChunk.school_id == school_id,
                KbChunk.is_enabled.is_(True),
                KbChunk.embedding_json.is_not(None),
                KbDocument.is_enabled.is_(True),
                KbDocument.status == "ready",
            )
        )
        if campus_id is not None:
            stmt = stmt.where(KbChunk.campus_id == campus_id)
        rows = await db.execute(stmt)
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
        self._remember(key, ids, matrix)
        logger.info("载入向量缓存 school=%s chunks=%s", school_id, len(ids))
        return ids, matrix

    def _remember(
        self, key: str, ids: list[uuid.UUID], matrix: np.ndarray
    ) -> None:
        """写入缓存并按容量淘汰最久未用的条目。"""
        with self._lock:
            self._cache[key] = (ids, matrix)
            self._cache.move_to_end(key)
            limit = max(1, int(settings.RAG_VECTOR_CACHE_ENTRIES))
            while len(self._cache) > limit:
                self._cache.popitem(last=False)

    async def search(self, db, embedding, top_k, *, school_id, campus_id=None, chunk_ids=None):
        ids, matrix = await self._load(db, school_id, campus_id)
        if not ids or not len(matrix):
            return []
        q = np.asarray(embedding, dtype=np.float32)
        q = q / max(float(np.linalg.norm(q)), 1e-8)
        k = min(top_k, len(ids))
        allowed = {str(c) for c in chunk_ids} if chunk_ids else None
        # 矩阵乘是同步 CPU 运算，直接跑会阻塞事件循环；矩阵只读，放线程里安全
        return await asyncio.to_thread(_top_k_scores, ids, matrix, q, k, allowed)

    def invalidate(self, school_id=None) -> None:
        """缓存 key 形如 `{school_id}:{campus}`，单校失效必须按前缀清理。

        早期实现用 `pop(str(school_id))` 精确匹配，永远命中不到，
        导致重建索引后仍会召回已删除的 chunk。
        """
        with self._lock:
            if school_id is None:
                self._cache.clear()
            else:
                prefix = f"{school_id}:"
                for key in [k for k in self._cache if k.startswith(prefix)]:
                    self._cache.pop(key, None)


def _top_k_scores(
    ids: list[uuid.UUID],
    matrix: np.ndarray,
    q: np.ndarray,
    k: int,
    allowed: set[str] | None,
) -> list[tuple[uuid.UUID, float]]:
    """余弦相似度 top-k。放在线程里跑，避免阻塞事件循环。"""
    scores = matrix @ q
    if allowed is not None:
        mask = np.array([str(i) in allowed for i in ids])
        scores = np.where(mask, scores, -1.0)
    idx = np.argpartition(-scores, k - 1)[:k]
    idx = idx[np.argsort(-scores[idx])]
    return [(ids[int(i)], float(scores[int(i)])) for i in idx]


_store: VectorStore | None = None


def get_vector_store() -> VectorStore:
    global _store
    if _store is None:
        _store = PgVectorStore() if settings.vector_backend == "pgvector" else PythonVectorStore()
        logger.info("向量后端: %s", settings.vector_backend)
    return _store
