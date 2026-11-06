"""关键词召回：候选池必须先按相关性排序再截断。

原实现是 `WHERE ... ILIKE ... LIMIT 300` 再到 Python 打分，没有 ORDER BY，
取到的是物理顺序的前 300 条。语料超过 300 条后，真正命中查询词的片段
根本进不了候选池。这里造 351 条数据把这条缺陷钉住。
"""

from __future__ import annotations

import pytest
from sqlalchemy import delete, select

from app.db.session import session_scope
from app.models import KbChunk, KbDocument, School
from app.rag.retriever import _escape_like, _keyword_recall

pytestmark = pytest.mark.asyncio

QUESTION = "报到需要哪些材料"


async def test_target_chunk_beyond_old_limit_is_recalled(prepared_db):
    """目标片段排在物理顺序第 351 位，旧的 300 截断必然丢掉它。"""
    async with session_scope() as db:
        school = (await db.execute(select(School).where(School.code == "QMU"))).scalar_one()
        campus_id = school.campuses[0].id
        doc = KbDocument(
            school_id=school.id,
            campus_id=campus_id,
            title="召回排序回归测试",
            status="ready",
        )
        db.add(doc)
        await db.flush()

        filler = [
            KbChunk(
                document_id=doc.id,
                school_id=school.id,
                campus_id=campus_id,
                chunk_index=i,
                content=f"filler chunk number {i}",
                heading="",
            )
            for i in range(350)
        ]
        target = KbChunk(
            document_id=doc.id,
            school_id=school.id,
            campus_id=campus_id,
            chunk_index=999,
            content="报到当天请携带录取通知书与身份证等材料，材料不全会影响办理。",
            heading="新生报到 > 材料准备",
        )
        db.add_all([*filler, target])
        await db.flush()
        target_id = target.id
        doc_id = doc.id
        school_id = school.id

    try:
        async with session_scope() as db:
            hits = await _keyword_recall(db, school_id, campus_id, QUESTION, 10)
            ids = [h[0] for h in hits]
            assert target_id in ids, "命中查询词的片段必须能进候选池，与插入顺序无关"

            again = await _keyword_recall(db, school_id, campus_id, QUESTION, 10)
            assert [h[0] for h in again] == ids, "同一查询的结果顺序必须可复现"
    finally:
        async with session_scope() as db:
            await db.execute(delete(KbChunk).where(KbChunk.document_id == doc_id))
            await db.execute(delete(KbDocument).where(KbDocument.id == doc_id))


async def test_unrelated_chunks_are_not_recalled(prepared_db):
    """只有纯英文填充内容时，中文查询不应召回任何一条。"""
    async with session_scope() as db:
        school = (await db.execute(select(School).where(School.code == "QMU"))).scalar_one()
        campus_id = school.campuses[0].id
        doc = KbDocument(
            school_id=school.id,
            campus_id=campus_id,
            title="无关语料测试",
            status="ready",
        )
        db.add(doc)
        await db.flush()
        db.add_all(
            [
                KbChunk(
                    document_id=doc.id,
                    school_id=school.id,
                    campus_id=campus_id,
                    chunk_index=i,
                    content=f"nothing relevant here {i}",
                    heading="",
                )
                for i in range(5)
            ]
        )
        await db.flush()
        doc_id = doc.id
        school_id = school.id

    try:
        async with session_scope() as db:
            hits = await _keyword_recall(db, school_id, campus_id, "宿舍床位上铺下铺", 10)
            # 演示校自己的语料可能命中，只断言本文档的 chunk 没被召回
            async with session_scope() as db2:
                own = (
                    await db2.execute(
                        select(KbChunk.id).where(KbChunk.document_id == doc_id)
                    )
                ).scalars().all()
            assert not (set(own) & {h[0] for h in hits})
    finally:
        async with session_scope() as db:
            await db.execute(delete(KbChunk).where(KbChunk.document_id == doc_id))
            await db.execute(delete(KbDocument).where(KbDocument.id == doc_id))


async def test_like_wildcards_are_escaped():
    """用户输入里的 % 与 _ 不能被当成 LIKE 通配符。"""
    assert _escape_like("100%") == "100\\%"
    assert _escape_like("a_b") == "a\\_b"
    assert _escape_like("c\\d") == "c\\\\d"
    assert _escape_like("普通文本") == "普通文本"
