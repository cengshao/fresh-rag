"""管理端—知识库管理与问答测试台（按学校隔离）。"""

from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, Request, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import require_perms
from app.core.exceptions import NotFoundError, ValidationError
from app.core.pagination import Page, PageParams
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import KbChunk, KbDocument, User
from app.rag.indexer import index_document, remove_document_index
from app.rag.retriever import retrieve
from app.schemas.common import Message
from app.schemas.knowledge import (
    AskRequest, KbChunkOut, KbDocumentOut, KbDocumentUpdate, KbStats, SearchHit,
    SearchRequest, SearchResponse,
)
from app.services.audit import log_action
from app.services.chat_service import answer_once, chat_stats

router = APIRouter(prefix="/knowledge", tags=["管理端-知识库"])

_SAFE_NAME = re.compile(r"[^\w\u4e00-\u9fff.\-]+")


def _safe_filename(name: str) -> str:
    base = Path(name).name
    cleaned = _SAFE_NAME.sub("_", base).strip("._") or "document"
    return cleaned[:120]


def _doc_query(tenant: TenantContext):
    stmt = select(KbDocument)
    if tenant.school_id is not None:
        stmt = stmt.where(KbDocument.school_id == tenant.school_id)
    return stmt


async def _load_doc(db: AsyncSession, tenant: TenantContext, doc_id: uuid.UUID) -> KbDocument:
    doc = (
        await db.execute(_doc_query(tenant).where(KbDocument.id == doc_id))
    ).scalar_one_or_none()
    if doc is None:
        raise NotFoundError("文档不存在")
    return doc


@router.get("/documents", response_model=Page[KbDocumentOut], summary="文档列表")
async def list_documents(
    campus_id: uuid.UUID | None = Query(None),
    status: str | None = Query(None),
    category: str | None = Query(None),
    q: str | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    _: User = Depends(require_perms("knowledge:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    stmt = _doc_query(tenant)
    campus_id = tenant.require_campus(campus_id)
    if campus_id:
        stmt = stmt.where(KbDocument.campus_id == campus_id)
    if status:
        stmt = stmt.where(KbDocument.status == status)
    if category:
        stmt = stmt.where(KbDocument.category == category)
    if q:
        stmt = stmt.where(KbDocument.title.ilike(f"%{q}%"))
    total = int((await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one())
    rows = (
        await db.execute(
            stmt.order_by(KbDocument.created_at.desc())
            .offset((page - 1) * size).limit(size)
        )
    ).scalars().all()
    return Page.build(list(rows), total, PageParams(page=page, size=size))


@router.post("/documents", response_model=KbDocumentOut, status_code=201, summary="上传文档并建索引")
async def upload_document(
    request: Request,
    background: BackgroundTasks,
    campus_id: uuid.UUID = Form(...),
    title: str = Form(""),
    category: str = Form("general"),
    file: UploadFile = File(...),
    user: User = Depends(require_perms("knowledge:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    campus_id = tenant.require_campus(campus_id)
    if campus_id is None:
        raise ValidationError("请先配置校区")

    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in settings.allowed_doc_ext:
        raise ValidationError(f"不支持的文件类型 {suffix}，支持：{settings.ALLOWED_DOC_EXT}")

    blob = await file.read()
    size_mb = len(blob) / 1024 / 1024
    if size_mb > settings.MAX_UPLOAD_MB:
        raise ValidationError(f"文件超过 {settings.MAX_UPLOAD_MB}MB 限制")
    if not blob:
        raise ValidationError("文件内容为空")

    checksum = hashlib.sha256(blob).hexdigest()
    exists = (
        await db.execute(
            select(KbDocument).where(
                KbDocument.school_id == tenant.school_id,
                KbDocument.campus_id == campus_id,
                KbDocument.checksum == checksum,
                KbDocument.status == "ready",
            )
        )
    ).scalars().first()
    if exists:
        raise ValidationError("该文件内容已存在（校验值重复），如需更新请先删除旧文档")

    doc_id = uuid.uuid4()
    safe_name = _safe_filename(file.filename or "document")
    target_dir = settings.upload_path / "kb" / str(campus_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{doc_id.hex}_{safe_name}"
    target.write_bytes(blob)

    doc = KbDocument(
        id=doc_id, school_id=tenant.school_id, campus_id=campus_id,
        title=(title or Path(safe_name).stem)[:200], category=category, file_name=safe_name,
        file_path=str(target), file_type=suffix.lstrip("."), file_size=len(blob),
        checksum=checksum, status="pending", uploaded_by=user.id,
    )
    db.add(doc)
    await log_action(
        db, action="upload", module="knowledge", target=doc.title,
        detail={"size": len(blob), "type": suffix}, user=user, request=request,
        school_id=tenant.school_id,
    )
    await db.commit()
    await db.refresh(doc)

    background.add_task(index_document, doc_id)
    return doc


@router.put("/documents/{doc_id}", response_model=KbDocumentOut, summary="更新文档元信息")
async def update_document(
    doc_id: uuid.UUID,
    payload: KbDocumentUpdate,
    request: Request,
    user: User = Depends(require_perms("knowledge:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    doc = await _load_doc(db, tenant, doc_id)
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(doc, k, v)
    if data.get("is_enabled") is False:
        doc.status = "disabled"
    elif data.get("is_enabled") is True and doc.status == "disabled":
        doc.status = "ready" if doc.chunk_count else "pending"
    await log_action(
        db, action="update", module="knowledge", target=doc.title,
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    await db.refresh(doc)
    return doc


@router.delete("/documents/{doc_id}", response_model=Message, summary="删除文档及其索引")
async def delete_document(
    doc_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_perms("knowledge:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    doc = await _load_doc(db, tenant, doc_id)
    title = doc.title
    await remove_document_index(doc_id)
    await db.delete(doc)
    await log_action(
        db, action="delete", module="knowledge", target=title,
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    return Message(message="文档与索引已删除")


@router.post("/documents/{doc_id}/reindex", response_model=Message, summary="重建文档索引")
async def reindex_document(
    doc_id: uuid.UUID,
    background: BackgroundTasks,
    user: User = Depends(require_perms("knowledge:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    doc = await _load_doc(db, tenant, doc_id)
    doc.status = "pending"
    doc.error_message = ""
    await db.commit()
    background.add_task(index_document, doc_id, True)
    return Message(message="已提交重建任务，请稍后刷新查看状态")


@router.get("/documents/{doc_id}/chunks", response_model=Page[KbChunkOut], summary="查看切片")
async def list_chunks(
    doc_id: uuid.UUID,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    _: User = Depends(require_perms("knowledge:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    await _load_doc(db, tenant, doc_id)
    stmt = select(KbChunk).where(KbChunk.document_id == doc_id).order_by(KbChunk.chunk_index)
    total = int((await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one())
    rows = (
        await db.execute(stmt.offset((page - 1) * size).limit(size))
    ).scalars().all()
    return Page.build(list(rows), total, PageParams(page=page, size=size))


@router.post("/search", response_model=SearchResponse, summary="检索测试（不走向量阈值）")
async def search_test(
    payload: SearchRequest,
    user: User = Depends(require_perms("knowledge:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    campus_id = tenant.require_campus(payload.campus_id)
    hits, stats = await retrieve(
        db, payload.query, tenant.school_id, campus_id, top_k=payload.top_k,
        rerank_top_n=payload.rerank_top_n, apply_threshold=False,
    )
    return SearchResponse(
        query=payload.query,
        hits=[
            SearchHit(
                chunk_id=h.chunk_id, document_id=h.document_id, document_title=h.document_title,
                content=h.content, heading=h.heading, page_no=h.page_no,
                score=h.rrf_score, vector_score=h.vector_score,
                keyword_score=h.keyword_score, rerank_score=h.rerank_score,
            )
            for h in hits
        ],
        vector_hits=stats.get("vector_hits", 0),
        keyword_hits=stats.get("keyword_hits", 0),
        latency_ms=stats.get("latency_ms", 0),
    )


@router.post("/ask", summary="问答测试台（非流式）")
async def ask_test(
    payload: AskRequest,
    user: User = Depends(require_perms("knowledge:chat")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    campus_id = tenant.require_campus(payload.campus_id)
    return await answer_once(
        question=payload.question, school_id=tenant.school_id, campus_id=campus_id,
        top_k=payload.top_k,
    )


@router.get("/stats", response_model=KbStats, summary="知识库统计")
async def knowledge_stats(
    campus_id: uuid.UUID | None = Query(None),
    _: User = Depends(require_perms("knowledge:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    campus_id = tenant.require_campus(campus_id)
    doc_stmt = _doc_query(tenant)
    chunk_stmt = select(func.count()).select_from(KbChunk).where(
        KbChunk.school_id == tenant.school_id
    )
    if campus_id:
        doc_stmt = doc_stmt.where(KbDocument.campus_id == campus_id)
        chunk_stmt = chunk_stmt.where(KbChunk.campus_id == campus_id)
    docs = (await db.execute(doc_stmt)).scalars().all()
    chunk_count = int((await db.execute(chunk_stmt)).scalar_one())
    chat = await chat_stats(db, tenant.school_id)
    return KbStats(
        document_count=len(docs),
        ready_count=sum(1 for d in docs if d.status == "ready"),
        failed_count=sum(1 for d in docs if d.status == "failed"),
        chunk_count=chunk_count,
        char_count=sum(d.char_count for d in docs),
        **chat,
    )
