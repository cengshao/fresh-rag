"""上传落盘：分块读写 + 大小限制 + 避免阻塞事件循环。"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

from fastapi import UploadFile

_CONCURRENCY = asyncio.Semaphore(4)
CHUNK = 1024 * 1024

# 只做「扩展名与文件头是否自洽」的最低校验：挡住把可执行文件改名成 .pdf 这类投毒，
# 不做完整格式解析（那是解析器的活）。
MAGIC_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".pdf": (b"%PDF",),
    # docx/xlsx 都是 ZIP 容器
    ".docx": (b"PK\x03\x04",),
    ".xlsx": (b"PK\x03\x04",),
    # 老版 doc/xls 是 OLE2 复合文档
    ".doc": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
    ".xls": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
}
TEXT_SUFFIXES = frozenset({".txt", ".md", ".csv", ".html", ".htm"})


def sniff_document_kind(head: bytes, suffix: str) -> bool:
    """文件头是否与扩展名自洽。未知类型放行，交给 MIME 与大小校验。"""
    suffix = suffix.lower()
    if suffix in TEXT_SUFFIXES:
        # 文本文件不应出现 NUL 字节（二进制伪装成 .txt）
        return b"\x00" not in head
    signatures = MAGIC_SIGNATURES.get(suffix)
    if signatures is None:
        return True
    return any(head.startswith(sig) for sig in signatures)


def _copy_limited(src, dest: Path, max_bytes: int) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with dest.open("wb") as out:
        while True:
            chunk = src.read(CHUNK)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                out.close()
                dest.unlink(missing_ok=True)
                raise ValueError(f"文件超过 {max_bytes // 1024 // 1024}MB 限制")
            digest.update(chunk)
            out.write(chunk)
    return size, digest.hexdigest()


async def save_upload_limited(
    file: UploadFile, target: Path, max_bytes: int
) -> tuple[int, str]:
    target.parent.mkdir(parents=True, exist_ok=True)
    async with _CONCURRENCY:
        try:
            return await asyncio.to_thread(_copy_limited, file.file, target, max_bytes)
        except ValueError:
            raise
        except OSError as exc:
            target.unlink(missing_ok=True)
            raise ValueError("文件保存失败，请稍后重试") from exc
