"""FAQ 进检索池：后台维护的常见问题应当能像文档一样被问答检索到。

这两个用例守的是同一件事——**索引永远可以从 FAQ 表重建**：
- 新增后重建 → 能检索到；
- 删除后重建 → 检索不到，不留脏切片。
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.db.session import session_scope
from app.models import Faq, KbDocument
from app.services.faq_index import FAQ_DOC_TITLE, sync_school_faq_index

FAQ_PAYLOAD = {
    "question": "校园卡丢了怎么补办",
    "answer": "到一卡通服务大厅现场制卡，约 15 分钟取卡，需携带身份证并缴纳 20 元工本费。",
    "category": "service",
    "keywords": "校园卡,补办,一卡通",
}


async def _search(client, headers, query: str) -> list[dict]:
    res = await client.post(
        "/api/v1/admin/knowledge/search", json={"query": query}, headers=headers
    )
    assert res.status_code == 200, res.text
    return res.json()["hits"]


async def test_faq_enters_retrieval_after_sync(client, admin_headers, demo_school):
    created = await client.post(
        "/api/v1/admin/notice/faqs", json=FAQ_PAYLOAD, headers=admin_headers
    )
    assert created.status_code == 201, created.text
    faq_id = created.json()["id"]

    # 自动同步是后台任务（不阻塞写入），这里显式同步一次，断言结果
    synced = await client.post("/api/v1/admin/knowledge/faq-sync", headers=admin_headers)
    assert synced.status_code == 200, synced.text
    assert synced.json()["docs"] >= 1
    assert synced.json()["failed"] == 0

    hits = await _search(client, admin_headers, "校园卡补办")
    assert hits, "FAQ 同步后应能检索到"
    # 引用要能区分来源：标题统一是「常见问题（后台维护）」，正文是答案原文
    assert any(h["document_title"] == FAQ_DOC_TITLE for h in hits)
    assert any("一卡通服务大厅" in h["content"] for h in hits)

    await client.delete(f"/api/v1/admin/notice/faqs/{faq_id}", headers=admin_headers)


async def test_faq_document_rebuilds_after_delete(client, admin_headers, demo_school):
    created = await client.post(
        "/api/v1/admin/notice/faqs", json=FAQ_PAYLOAD, headers=admin_headers
    )
    assert created.status_code == 201, created.text
    faq_id = created.json()["id"]

    await client.post("/api/v1/admin/knowledge/faq-sync", headers=admin_headers)
    before = await _search(client, admin_headers, "校园卡补办")
    assert any(h["document_title"] == FAQ_DOC_TITLE for h in before)

    # 删掉这条 FAQ 再重建：切片必须消失（FAQ 是物理删除，重建即真相）
    deleted = await client.delete(
        f"/api/v1/admin/notice/faqs/{faq_id}", headers=admin_headers
    )
    assert deleted.status_code == 200, deleted.text

    await client.post("/api/v1/admin/knowledge/faq-sync", headers=admin_headers)
    after = await _search(client, admin_headers, "校园卡补办")
    assert not any("一卡通服务大厅" in h["content"] for h in after), "删除后不应残留切片"


async def test_sync_is_idempotent(client, admin_headers, demo_school):
    """重复同步不应产生第二份 FAQ 文档，也不应把切片翻倍。"""
    school_id = uuid.UUID(str(demo_school["id"]))
    await sync_school_faq_index(school_id)
    first = await sync_school_faq_index(school_id)
    second = await sync_school_faq_index(school_id)

    async with session_scope() as db:
        docs = (
            await db.execute(
                select(KbDocument).where(
                    KbDocument.school_id == school_id,
                    KbDocument.title == FAQ_DOC_TITLE,
                )
            )
        ).scalars().all()
        faqs = (
            await db.execute(select(Faq).where(Faq.school_id == school_id))
        ).scalars().all()

    # 每个校区最多一份；没有 FAQ 的校区不生成文档
    campus_ids = {d.campus_id for d in docs}
    assert len(campus_ids) == len(docs), "同一校区出现了重复的 FAQ 文档"
    assert first["failed"] == 0 and second["failed"] == 0
    if not faqs:
        assert docs == [], "没有 FAQ 时不应留下空文档"
