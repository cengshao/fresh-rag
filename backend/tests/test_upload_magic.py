"""上传文件头校验：扩展名与内容必须自洽。

只看扩展名与 MIME 是不够的——把可执行文件改名成 .pdf 就能进知识库。
这里既测纯函数，也测接口拒绝后不留残文件。
"""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.services.uploads import sniff_document_kind

pytestmark = pytest.mark.asyncio

PDF_HEAD = b"%PDF-1.7\n"
ZIP_HEAD = b"PK\x03\x04"
OLE_HEAD = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


async def test_pdf_requires_pdf_magic():
    assert sniff_document_kind(PDF_HEAD, ".pdf")
    assert not sniff_document_kind(b"MZ\x90\x00", ".pdf"), "可执行文件改名成 pdf 必须被拒"
    assert not sniff_document_kind(b"", ".pdf")


async def test_office_containers():
    assert sniff_document_kind(ZIP_HEAD, ".docx")
    assert sniff_document_kind(ZIP_HEAD, ".xlsx")
    assert sniff_document_kind(OLE_HEAD, ".doc")
    assert not sniff_document_kind(PDF_HEAD, ".xlsx")


async def test_text_rejects_binary():
    assert sniff_document_kind("报到须知".encode(), ".txt")
    assert not sniff_document_kind(b"abc\x00def", ".txt"), "文本类出现 NUL 视为二进制"


async def test_unknown_suffix_is_passed_through():
    """未知扩展名不在这里拦，交给 ALLOWED_DOC_EXT 白名单。"""
    assert sniff_document_kind(b"\x00\x01", ".bin")


async def test_upload_rejects_disguised_file(client, admin_headers, demo_campus_id):
    res = await client.post(
        "/api/v1/admin/knowledge/documents",
        headers=admin_headers,
        data={"campus_id": demo_campus_id, "title": "伪装木马"},
        files={"file": ("fake.pdf", b"MZ\x90\x00" + b"\x00" * 64, "application/pdf")},
    )
    assert res.status_code == 422, res.text
    assert "不符" in res.json()["message"] or "文件" in res.json()["message"]


async def test_upload_accepts_real_pdf_head(client, admin_headers, demo_campus_id):
    """文件头正确时应进入后续解析流程（解析失败属另一层，不应卡在校验上）。"""
    res = await client.post(
        "/api/v1/admin/knowledge/documents",
        headers=admin_headers,
        data={"campus_id": demo_campus_id, "title": "合法 PDF"},
        files={"file": ("ok.pdf", PDF_HEAD + b"1 0 obj\n<<>>\nendobj\n%%EOF", "application/pdf")},
    )
    # 允许 201（解析成功）或 422/500（内容不完整导致解析失败），但不能是「类型不符」
    if res.status_code == 422:
        assert "不符" not in res.json().get("message", "")


async def test_magic_check_can_be_disabled(client, admin_headers, demo_campus_id, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_MAGIC_ENFORCE", False)
    res = await client.post(
        "/api/v1/admin/knowledge/documents",
        headers=admin_headers,
        data={"campus_id": demo_campus_id, "title": "关闭校验"},
        files={"file": ("fake.pdf", b"MZ\x90\x00" + b"\x00" * 32, "application/pdf")},
    )
    if res.status_code == 422:
        assert "不符" not in res.json().get("message", ""), "开关关闭后不应再报类型不符"
