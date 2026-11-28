"""把后台维护的 FAQ 同步进知识库索引。

为什么走「生成 Markdown 文档 → 复用 index_document」而不是另开一条检索通道：

- 切片、向量化、状态机、引用编号全部复用，检索链路一行不改，评测基线不受影响；
- 后台「知识库」页能直接看到这份文档与它的切片，管理员可以核对到底灌进去了什么；
- FAQ 有增删改时重跑一次即可，不需要维护 faq↔chunk 的映射表。

代价是「改完 FAQ 不会立刻生效」，所以提供三个入口：后台接口、CLI、以及 FAQ 写入后的
后台任务。约定：**索引永远可以重建，重建结果只取决于当前 FAQ 表**，因此删除也是安全的
（FAQ 行被物理删除后，重建时自然消失）。
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from pathlib import Path

from sqlalchemy import delete, select

from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import SessionFactory
from app.models import Campus, Faq, KbChunk, KbDocument, School

logger = get_logger(__name__)

FAQ_DOC_TITLE = "常见问题（后台维护）"
FAQ_SOURCE_PREFIX = "faq://"


def _render_markdown(school_name: str, campus_name: str, faqs: list[Faq]) -> str:
    """渲染成 Markdown：每个问题一个 ## 标题，切块时 heading 就是问题本身，引用可读。"""
    lines = [
        f"# {school_name} · 常见问题",
        "",
        f"本文件由后台「公告与 FAQ」自动生成，用于问答检索，覆盖校区：{campus_name}。",
        "内容以学校本次公布为准，如与正式通知不一致，以通知为准。",
        "",
    ]
    for faq in faqs:
        question = (faq.question or "").strip()
        answer = (faq.answer or "").strip()
        if not question or not answer:
            continue
        lines.append(f"## {question}")
        lines.append("")
        lines.append(answer)
        # 关键词单独成行，让关键词召回也能命中（FAQ 的关键词是人工维护的强信号）
        keywords = (faq.keywords or "").strip()
        if keywords:
            lines.append("")
            lines.append(f"关键词：{keywords}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def _doc_path(school_id: uuid.UUID, campus_id: uuid.UUID) -> tuple[Path, str]:
    """返回 (绝对路径, 相对路径)。相对路径写库，绝对路径用于落盘。"""
    base = Path(settings.upload_path)
    rel = Path("faq") / str(school_id) / f"campus-{campus_id}.md"
    return base / rel, rel.as_posix()


async def sync_school_faq_index(school_id: uuid.UUID | str) -> dict:
    """重建一所学校「每个校区一份」的 FAQ 文档索引。

    返回统计，便于接口/CLI 回显。任何单个校区失败都不影响其它校区。
    """
    school_id = school_id if isinstance(school_id, uuid.UUID) else uuid.UUID(str(school_id))
    result = {"school_id": str(school_id), "docs": 0, "chunks": 0, "removed": 0, "failed": 0}

    async with SessionFactory() as db:
        school = (
            await db.execute(select(School).where(School.id == school_id))
        ).scalar_one_or_none()
        if school is None:
            return {**result, "error": "school_not_found"}

        campuses = (
            await db.execute(select(Campus).where(Campus.school_id == school_id))
        ).scalars().all()
        faqs = (
            await db.execute(
                select(Faq)
                .where(Faq.school_id == school_id, Faq.is_active.is_(True))
                .order_by(Faq.sort_order, Faq.question)
            )
        ).scalars().all()

        # 每条 FAQ 归属：指定校区的只进那个校区，未指定的进本校所有校区
        plan: list[tuple[Campus, list[Faq], KbDocument | None]] = []
        for campus in campuses:
            scoped = [f for f in faqs if f.campus_id in (None, campus.id)]
            existing = (
                await db.execute(
                    select(KbDocument).where(
                        KbDocument.school_id == school_id,
                        KbDocument.campus_id == campus.id,
                        KbDocument.source_url == f"{FAQ_SOURCE_PREFIX}{school_id}",
                    )
                )
            ).scalar_one_or_none()
            plan.append((campus, scoped, existing))

        pending: list[uuid.UUID] = []
        for campus, scoped, existing in plan:
            if not scoped:
                if existing is not None:
                    await db.execute(delete(KbChunk).where(KbChunk.document_id == existing.id))
                    await db.delete(existing)
                    result["removed"] += 1
                continue

            content = _render_markdown(school.name, campus.name, scoped)
            blob = content.encode("utf-8")
            checksum = hashlib.sha256(blob).hexdigest()
            absolute, relative = _doc_path(school_id, campus.id)
            absolute.parent.mkdir(parents=True, exist_ok=True)
            absolute.write_bytes(blob)

            doc = existing
            if doc is None:
                doc = KbDocument(
                    school_id=school_id,
                    campus_id=campus.id,
                    title=FAQ_DOC_TITLE,
                    category="faq",
                    source_url=f"{FAQ_SOURCE_PREFIX}{school_id}",
                )
                db.add(doc)
            # 内容没变就跳过重建，避免每次改一条 FAQ 都重新调一遍 embedding
            if doc.status == "ready" and doc.checksum == checksum and doc.file_path == relative:
                continue
            doc.file_name = absolute.name
            doc.file_path = relative
            doc.file_type = "md"
            doc.file_size = len(blob)
            doc.checksum = checksum
            doc.status = "pending"
            doc.error_message = ""
            doc.is_enabled = True
            await db.flush()
            pending.append(doc.id)

        await db.commit()

    for doc_id in pending:
        try:
            from app.rag.indexer import index_document

            # index_document 内部已捕获异常并返回 status=failed，这里只看结果
            summary = await index_document(doc_id, force=True)
            if summary.get("status") == "failed":
                result["failed"] += 1
                logger.warning("FAQ 索引重建失败 doc=%s err=%s", doc_id, summary.get("error"))
                continue
            result["docs"] += 1
            result["chunks"] += int(summary.get("chunks") or 0)
        except Exception as exc:  # noqa: BLE001 - 单个校区失败不影响其它校区
            result["failed"] += 1
            logger.exception("FAQ 索引重建失败 doc=%s err=%s", doc_id, exc)

    logger.info("FAQ 索引同步完成 %s", result)
    return result


_background_tasks: set[asyncio.Task] = set()


def schedule_faq_index(school_id: uuid.UUID | None) -> None:
    """FAQ 写入后异步重建索引。

    故意不 await：embedding 调用是秒级外部请求，不能让管理员等它。
    失败只记日志——索引是「可以重建的派生数据」，丢了重跑即可，不能反过来拖累业务写入。
    """
    if school_id is None or not settings.FAQ_AUTO_INDEX:
        return

    async def _run() -> None:
        try:
            await sync_school_faq_index(school_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("FAQ 索引后台重建失败 school=%s err=%s", school_id, exc)

    try:
        task = asyncio.get_running_loop().create_task(_run())
    except RuntimeError:
        # 没有运行中的事件循环（CLI 同步调用场景）：交给调用方显式 await
        logger.debug("无事件循环，跳过 FAQ 异步索引")
        return
    # 持有一个强引用，防止任务在完成前被 GC
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
