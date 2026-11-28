"""管理端—知识库管理与问答测试台（按学校隔离）。"""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, Request, UploadFile
from pydantic import BaseModel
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
    AskRequest,
    KbChunkOut,
    KbDocumentOut,
    KbDocumentUpdate,
    KbStats,
    SearchHit,
    SearchRequest,
    SearchResponse,
)
from app.services.audit import log_action
from app.services.chat_service import answer_once, chat_stats
from app.services.faq_index import sync_school_faq_index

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
    resolved_campus = tenant.require_campus(campus_id)
    if resolved_campus is None:
        raise ValidationError("请先配置校区")
    campus_id = resolved_campus

    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in settings.allowed_doc_ext:
        raise ValidationError(f"不支持的文件类型 {suffix}，支持：{settings.ALLOWED_DOC_EXT}")

    from app.services.uploads import sniff_document_kind

    if settings.UPLOAD_MAGIC_ENFORCE:
        head = await file.read(16)
        # 必须复位：否则接下来落盘的文件会少掉这 16 字节
        await file.seek(0)
        if not sniff_document_kind(head, suffix):
            raise ValidationError(f"文件内容与扩展名 {suffix} 不符，请上传真实文件")

    doc_id = uuid.uuid4()
    safe_name = _safe_filename(file.filename or "document")
    target_dir = settings.upload_path / "kb" / str(campus_id)
    target = target_dir / f"{doc_id.hex}_{safe_name}"
    from app.services.file_scan import FileScanError, scan_upload
    from app.services.files import to_relative_path
    from app.services.uploads import save_upload_limited

    try:
        size, checksum = await save_upload_limited(
            file, target, settings.MAX_UPLOAD_MB * 1024 * 1024
        )
        await scan_upload(target)
    except (ValueError, FileScanError) as exc:
        raise ValidationError(str(exc)) from exc
    if not size:
        target.unlink(missing_ok=True)
        raise ValidationError("文件内容为空")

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
        target.unlink(missing_ok=True)
        raise ValidationError("该文件内容已存在（校验值重复），如需更新请先删除旧文档")

    doc = KbDocument(
        id=doc_id, school_id=tenant.school_id, campus_id=campus_id,
        title=(title or Path(safe_name).stem)[:200], category=category, file_name=safe_name,
        file_path=to_relative_path(target), file_type=suffix.lstrip("."), file_size=size,
        checksum=checksum, status="pending", uploaded_by=user.id,
    )
    db.add(doc)
    await log_action(
        db, action="upload", module="knowledge", target=doc.title,
        detail={"size": size, "type": suffix}, user=user, request=request,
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
    if tenant.school_id is None:
        # 平台超管未指定学校时不能拿全库检索，直接拒绝
        raise ValidationError("请先选择学校")
    return await answer_once(
        question=payload.question, school_id=tenant.school_id, campus_id=campus_id,
        top_k=payload.top_k,
    )


@router.post("/faq-sync", summary="把后台 FAQ 重建进问答索引")
async def sync_faq_index(
    request: Request,
    user: User = Depends(require_perms("knowledge:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    """FAQ 是维护成本最低的语料：后台改完不该还要人记得「去同步一下」。

    正常路径由 FAQ 增删改自动触发；这个接口用于批量导入后补跑、或索引失败后重建。
    """
    if tenant.school_id is None:
        raise ValidationError("请先选择学校")
    tenant.ensure_writable()
    result = await sync_school_faq_index(tenant.school_id)
    await log_action(
        db, action="sync", module="knowledge", target="faq",
        detail=result, user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    return result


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


# ---------------- 未命中问题运营闭环 ----------------


@router.get("/unresolved", summary="未解决问题列表")
async def unresolved_questions(
    limit: int = Query(50, ge=1, le=200),
    _: User = Depends(require_perms("knowledge:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    """列出触发兜底回答的问题，供运营补充 FAQ 或知识文档。"""
    from app.models import ChatMessage, ChatSession

    rows = (
        await db.execute(
            select(ChatMessage, ChatSession)
            .join(ChatSession, ChatSession.id == ChatMessage.session_id)
            .where(
                ChatSession.school_id == tenant.school_id,
                ChatMessage.role == "assistant",
                ChatMessage.is_fallback.is_(True),
                ChatMessage.resolved_action == "",
            )
            .order_by(ChatMessage.created_at.desc())
            .limit(limit)
        )
    ).all()

    questions: list[dict] = []
    for msg, session in rows:
        prev = (
            await db.execute(
                select(ChatMessage)
                .where(
                    ChatMessage.session_id == session.id,
                    ChatMessage.role == "user",
                    ChatMessage.created_at <= msg.created_at,
                )
                .order_by(ChatMessage.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        questions.append(
            {
                "message_id": str(msg.id),
                "question": prev.content if prev else "",
                "created_at": msg.created_at.isoformat() if msg.created_at else "",
                "answered": (msg.content or "")[:160],
            }
        )
    return {"total": len(questions), "items": questions}


class ResolveRequest(BaseModel):
    action: str = "faq"            # faq / ignored
    answer: str = ""               # 转 FAQ 时的答案
    question: str = ""


@router.post("/unresolved/{message_id}/resolve", summary="处理未解决问题")
async def resolve_unresolved(
    message_id: uuid.UUID,
    payload: ResolveRequest,
    request: Request,
    user: User = Depends(require_perms("knowledge:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):

    from app.models import ChatMessage, ChatSession, Faq

    tenant.ensure_writable()
    # 只按 id 取会跨校：必须确认消息所属会话属于本校，否则可把别校问答转成本校 FAQ
    msg = await db.get(ChatMessage, message_id)
    if msg is None:
        raise NotFoundError("消息不存在")
    session_owner = (
        await db.execute(
            select(ChatSession.school_id).where(ChatSession.id == msg.session_id)
        )
    ).scalar_one_or_none()
    if session_owner != tenant.school_id:
        raise NotFoundError("消息不存在")
    if payload.action not in ("faq", "ignored"):
        raise ValidationError("action 只能是 faq 或 ignored")

    if payload.action == "faq":
        if not payload.question.strip() or not payload.answer.strip():
            raise ValidationError("转为 FAQ 需要填写问题与答案")
        db.add(
            Faq(
                school_id=tenant.school_id, campus_id=tenant.main_campus_id,
                question=payload.question.strip()[:200],
                answer=payload.answer.strip(),
                category="未命中补充", keywords=payload.question.strip()[:60],
                is_active=True, sort_order=99,
            )
        )

    msg.resolved_action = payload.action
    await log_action(
        db, action=f"resolve_question_{payload.action}", module="knowledge",
        target=payload.question[:40], user=user, request=request,
        school_id=tenant.school_id,
    )
    await db.commit()
    return {"message": "已转为 FAQ" if payload.action == "faq" else "已标记忽略"}
