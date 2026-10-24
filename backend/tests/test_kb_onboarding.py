"""知识库接入：清洗、去重、元数据门禁与版本切换。"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.services.kb_onboarding import (
    clean_markdown,
    content_checksum,
    extract_source_urls,
    import_manifest_documents,
    scan_inventory,
    validate_manifest,
)


def test_clean_markdown_keeps_facts_and_removes_noise():
    raw = """# @2026级新生，报到指南来啦！

泉州师范学院

_2026年09月04日 09:00_ __ _ _ _ _ _ 福建  _

在小说阅读器读本章

去阅读

** 01｜报到流程 **

9月5日，学校将在 ** 泉州站 ** 设新生接待处。

A. 从泉州动车站出发，K1路公交车可直达。

![](https://mmbiz.qpic.cn/example.jpg)

编辑：张三

预览时标签不可点
"""
    cleaned = clean_markdown(
        raw,
        title="泉州师范学院｜2026级新生，报到指南来啦！",
        school_name="泉州师范学院",
        source_url="https://mp.weixin.qq.com/s/example",
        published_at="2026-09-04",
    )
    assert cleaned.startswith("# 泉州师范学院｜")
    assert "原文链接：https://mp.weixin.qq.com/s/example" in cleaned
    assert "9月5日" in cleaned and "K1路" in cleaned
    assert "## 报到流程" in cleaned
    assert "在小说阅读器" not in cleaned
    assert "编辑：张三" not in cleaned
    assert "mmbiz.qpic.cn" not in cleaned


def test_content_checksum_ignores_formatting_whitespace():
    assert content_checksum("报到  时间\n9月5日") == content_checksum("报到 时间 9月5日")


def test_extract_source_urls_from_download_log(tmp_path: Path):
    log = tmp_path / "log20261024.txt"
    log.write_text(
        "[2026-10-24 12:00:00] [INFO] 开始下载 ，链接：https://mp.weixin.qq.com/s/abc\n"
        "[2026-10-24 12:00:01] [INFO] 下载封面 某校新生指南，链接：https://mmbiz.qpic.cn/x\n",
        encoding="utf-8",
    )
    mapping = extract_source_urls([log])
    assert mapping["某校新生指南"]["url"] == "https://mp.weixin.qq.com/s/abc"
    assert mapping["某校新生指南"]["log_file"] == "log20261024.txt"


def test_inventory_marks_exact_duplicates(tmp_path: Path):
    folder = tmp_path / "厦门大学"
    folder.mkdir()
    (folder / "a.jpg").write_bytes(b"same-image")
    (folder / "b.jpg").write_bytes(b"same-image")
    (folder / "guide.md").write_text("# 指南\n\n正文", encoding="utf-8")
    rows = scan_inventory(tmp_path)
    shots = [row for row in rows if row["extension"] == ".jpg"]
    assert len(rows) == 3
    assert shots[0]["duplicate_group"] == shots[1]["duplicate_group"]
    assert shots[0]["disposition"] == "duplicate_evidence"
    assert next(row for row in rows if row["extension"] == ".md")["asset_role"] == "adopted_content"


def _document(content: str, *, approved: bool = True) -> dict:
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return {
        "document_key": "qmu-onboarding-test",
        "school_code": "QMU",
        "school_name": "启明大学",
        "title": "启明大学｜接入测试文档",
        "category": "报到须知",
        "tags": ["测试", "2026级"],
        "language": "zh-CN",
        "academic_year": "2026-2027",
        "source_file": "source.md",
        "source_url": "https://example.edu.cn/guide",
        "source_checksum": digest,
        "content_checksum": digest,
        "normalized_checksum": content_checksum(content),
        "file": "doc.md",
        "version": 1,
        "effective_from": "2026-08-01",
        "effective_to": "2027-08-31",
        "review_status": "engineering_reviewed",
        "publish_approved": approved,
        "release": {"staging_approved": approved, "production_approved": False},
        "review": {"school_reviewed": False, "production_approved": False},
    }


async def _cleanup(title: str) -> None:
    from app.db.session import session_scope
    from app.models import KbDocument
    from app.rag.indexer import remove_document_index

    async with session_scope() as db:
        rows = (
            await db.execute(select(KbDocument).where(KbDocument.title == title))
        ).scalars().all()
        for row in rows:
            await remove_document_index(row.id)
            await db.delete(row)


async def test_import_is_idempotent_and_switches_versions(tmp_path: Path, prepared_db):
    from app.db.session import session_scope
    from app.models import KbDocument, User

    base = "# 启明大学｜接入测试文档\n\n> 来源：启明大学官方公开信息\n\n"
    content = base + ("报到时请携带录取通知书。\n\n" * 40)
    doc = _document(content)
    (tmp_path / "doc.md").write_bytes(content.encode("utf-8"))
    manifest = {
        "documents": [doc],
        "excluded": [],
        "retire_after_import": [],
    }

    async with session_scope() as db:
        operator = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        first = await import_manifest_documents(
            db,
            manifest=manifest,
            base_dir=tmp_path,
            upload_root=settings.upload_path,
            school_code="QMU",
            target="staging",
            publish=True,
            operator=operator,
        )
    assert first[0]["status"] == "created", first
    assert first[0]["enabled"] is True

    async with session_scope() as db:
        operator = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        second = await import_manifest_documents(
            db,
            manifest=manifest,
            base_dir=tmp_path,
            upload_root=settings.upload_path,
            school_code="QMU",
            target="staging",
            publish=True,
            operator=operator,
        )
    assert second[0]["status"] == "skipped", second

    changed = base + ("报到时请携带录取通知书与身份证。\n\n" * 40)
    doc2 = _document(changed)
    (tmp_path / "doc.md").write_bytes(changed.encode("utf-8"))
    async with session_scope() as db:
        operator = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        third = await import_manifest_documents(
            db,
            manifest={"documents": [doc2], "excluded": [], "retire_after_import": []},
            base_dir=tmp_path,
            upload_root=settings.upload_path,
            school_code="QMU",
            target="staging",
            publish=True,
            operator=operator,
        )
    assert third[0]["status"] == "created", third
    assert third[0]["version"] == 2

    async with session_scope() as db:
        rows = (
            await db.execute(
                select(KbDocument)
                .where(KbDocument.title == doc["title"])
                .order_by(KbDocument.version)
            )
        ).scalars().all()
        assert [row.version for row in rows] == [1, 2]
        assert rows[0].is_enabled is False
        assert rows[1].is_enabled is True

        # 禁用后即使 chunk 仍在，也不得通过向量召回泄露。
        from app.models import Campus, School
        from app.rag.retriever import retrieve

        school = (await db.execute(select(School).where(School.code == "QMU"))).scalar_one()
        campus = (
            await db.execute(select(Campus).where(Campus.school_id == school.id))
        ).scalars().first()
        for row in rows:
            row.is_enabled = False
            row.status = "disabled"
        await db.commit()
        hits, _ = await retrieve(
            db, "报到时携带录取通知书", school.id, campus.id, top_k=10, apply_threshold=False
        )
        assert all(hit.document_title != doc["title"] for hit in hits)

    await _cleanup(doc["title"])


async def test_production_publish_requires_school_review(tmp_path: Path, prepared_db):
    content = "# 启明大学｜接入测试文档\n\n" + ("正文。" * 100)
    doc = _document(content, approved=True)
    doc["release"]["production_approved"] = False
    (tmp_path / "doc.md").write_bytes(content.encode("utf-8"))
    from app.db.session import session_scope

    async with session_scope() as db:
        with pytest.raises(PermissionError):
            await import_manifest_documents(
                db,
                manifest={"documents": [doc], "excluded": []},
                base_dir=tmp_path,
                upload_root=settings.upload_path,
                school_code="QMU",
                target="production",
                publish=True,
            )


def test_manifest_validation_rejects_missing_source(tmp_path: Path):
    content = "# 启明大学｜接入测试文档\n\n" + ("正文。" * 100)
    doc = _document(content)
    (tmp_path / "doc.md").write_bytes(content.encode("utf-8"))
    manifest = {"documents": [doc], "excluded": [], "source_root": str(tmp_path)}
    issues = validate_manifest(manifest, base_dir=tmp_path, source_root=tmp_path)
    assert any("源文件不存在" in issue for issue in issues)
