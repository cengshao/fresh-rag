"""上传落盘：分块读写 + 大小限制 + 避免阻塞事件循环。"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

from fastapi import UploadFile

_CONCURRENCY = asyncio.Semaphore(4)
CHUNK = 1024 * 1024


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
