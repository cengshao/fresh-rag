"""文档索引：解析 → 切块 → 向量化 → 落库，支持增量与重建。"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, or_, select, update

from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import SessionFactory
from app.models import KbChunk, KbDocument
from app.rag.loader import load_document
from app.rag.provider import embed_texts
from app.rag.splitter import split_blocks
from app.rag.store import get_vector_store
from app.services.files import resolve_upload_path

logger = get_logger(__name__)


async def _set_status(doc_id: uuid.UUID, status: str, error: str = "") -> None:
    async with SessionFactory() as db:
        doc = (await db.execute(select(KbDocument).where(KbDocument.id == doc_id))).scalar_one_or_none()
        if doc is None:
            return
        doc.status = status
        if error:
            doc.error_message = error[:2000]
        await db.commit()


async def index_document(doc_id: uuid.UUID | str, force: bool = False) -> dict:
    """同步执行索引，返回结果摘要。调用方负责放到后台任务线程。"""
    doc_id = doc_id if isinstance(doc_id, uuid.UUID) else uuid.UUID(str(doc_id))
    async with SessionFactory() as db:
        doc = (await db.execute(select(KbDocument).where(KbDocument.id == doc_id))).scalar_one_or_none()
        if doc is None:
            return {"doc_id": str(doc_id), "status": "missing"}
        if doc.status == "ready" and not force:
            return {"doc_id": str(doc_id), "status": "ready", "skipped": True}
        file_path, campus_id, title = doc.file_path, doc.campus_id, doc.title
        school_id = doc.school_id
        doc.status = "parsing"
        doc.error_message = ""
        await db.commit()

    try:
        source = resolve_upload_path(file_path)
        if source is None:
            raise RuntimeError("文档路径不在上传目录内，可能已丢失")
        parsed = await asyncio.to_thread(load_document, source)
        chunks = await asyncio.to_thread(
            split_blocks, parsed.blocks, settings.CHUNK_SIZE, settings.CHUNK_OVERLAP
        )
        if not chunks:
            raise RuntimeError("切块结果为空，请检查文档内容")

        await _set_status(doc_id, "indexing")
        texts = [
            f"{c.heading}\n{c.content}" if c.heading else c.content for c in chunks
        ]
        vectors = await embed_texts(texts)
        if len(vectors) != len(chunks):
            raise RuntimeError(f"向量数量不匹配：chunks={len(chunks)} vectors={len(vectors)}")

        store = get_vector_store()
        async with SessionFactory() as db:
            await store.delete_document(db, doc_id)
            await db.execute(delete(KbChunk).where(KbChunk.document_id == doc_id))
            await db.flush()

            use_json = settings.vector_backend == "python"
            new_chunks: list[KbChunk] = []
            for idx, (chunk, vec) in enumerate(zip(chunks, vectors, strict=False)):
                row = KbChunk(
                    document_id=doc_id,
                    school_id=school_id,
                    campus_id=campus_id,
                    chunk_index=idx,
                    content=chunk.content,
                    heading=chunk.heading[:400],
                    page_no=chunk.page_no,
                    tokens=chunk.tokens,
                    meta={"title": title},
                    embedding_json=json.dumps(vec, separators=(",", ":")) if use_json else None,
                )
                db.add(row)
                new_chunks.append(row)
            await db.flush()

            await store.upsert_many(
                db,
                [
                    (row.id, school_id, campus_id, doc_id, vec)
                    for row, vec in zip(new_chunks, vectors, strict=False)
                ],
            )

            doc = (await db.execute(select(KbDocument).where(KbDocument.id == doc_id))).scalar_one()
            doc.status = "ready"
            doc.chunk_count = len(new_chunks)
            doc.char_count = parsed.char_count
            doc.error_message = ""
            doc.indexed_at = datetime.now(UTC).isoformat(timespec="seconds")
            doc.version = (doc.version or 1)
            await db.commit()
        store.invalidate(school_id)
        logger.info("索引完成 doc=%s chunks=%s", doc_id, len(chunks))
        return {"doc_id": str(doc_id), "status": "ready", "chunks": len(chunks), "chars": parsed.char_count}
    except Exception as exc:
        logger.exception("文档索引失败 doc=%s", doc_id)
        await _set_status(doc_id, "failed", str(exc))
        return {"doc_id": str(doc_id), "status": "failed", "error": str(exc)}


async def remove_document_index(doc_id: uuid.UUID) -> None:
    async with SessionFactory() as db:
        store = get_vector_store()
        await store.delete_document(db, doc_id)
        await db.execute(delete(KbChunk).where(KbChunk.document_id == doc_id))
        await db.commit()
        store.invalidate()


STALE_INDEXING_MINUTES = 15


async def index_pending(limit: int = 20) -> list[dict]:
    """原子认领后索引。

    先 `UPDATE ... SET status='indexing' WHERE ... RETURNING id` 把待处理文档「抢」到本轮，
    避免 worker 与请求内后台任务同时索引同一文档、重复删写 chunk（多实例部署时尤其明显）。

    同时回收「卡死的 indexing」：进程在索引中途被杀（OOM、重启、建表失败）时，
    文档会永远停在 `indexing`，而认领条件只覆盖 pending/failed，导致它再也不会被重试。
    超过 15 分钟仍是 indexing 的，视为上次执行的残留，一并重新认领。
    """
    stale_before = datetime.now(UTC) - timedelta(minutes=STALE_INDEXING_MINUTES)

    async with SessionFactory() as db:
        claimed = (
            await db.execute(
                update(KbDocument)
                .where(
                    or_(
                        KbDocument.status.in_(("pending", "failed")),
                        and_(
                            KbDocument.status == "indexing",
                            KbDocument.updated_at < stale_before,
                        ),
                    )
                )
                .values(status="indexing")
                .returning(KbDocument.id)
                .execution_options(synchronize_session=False)
            )
        ).scalars().all()
        await db.commit()

    results = []
    for doc_id in claimed[:limit]:
        results.append(await index_document(doc_id))
    return results
