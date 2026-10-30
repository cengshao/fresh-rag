"""上传文件病毒扫描适配器。

默认关闭，便于本地零依赖运行；生产可接 ClamAV（clamd INSTREAM）。
外部扫描不可用时默认 fail-closed，避免把未知文件直接落库。
"""

from __future__ import annotations

import asyncio
import socket
from pathlib import Path

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class FileScanError(RuntimeError):
    pass


def _clamd_scan(path: Path) -> None:
    with socket.create_connection(
        (settings.CLAMAV_HOST, settings.CLAMAV_PORT),
        timeout=settings.FILE_SCAN_TIMEOUT,
    ) as sock:
        sock.sendall(b"zINSTREAM\0")
        with path.open("rb") as stream:
            while True:
                block = stream.read(1024 * 1024)
                if not block:
                    break
                sock.sendall(len(block).to_bytes(4, "big") + block)
        sock.sendall((0).to_bytes(4, "big"))
        result = sock.recv(4096).decode("utf-8", "replace").strip()
    if "FOUND" in result:
        raise FileScanError("文件安全扫描未通过")
    if "OK" not in result:
        raise FileScanError("文件安全扫描服务返回异常")


async def scan_upload(path: Path) -> None:
    if not settings.FILE_SCAN_ENABLED:
        return
    try:
        await asyncio.to_thread(_clamd_scan, path)
    except FileScanError:
        path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        logger.exception("文件扫描失败 path=%s", path)
        if settings.FILE_SCAN_FAIL_CLOSED:
            path.unlink(missing_ok=True)
            raise FileScanError("文件安全扫描暂时不可用，请稍后重试") from exc
        logger.warning("文件扫描失败但配置为放行 path=%s", path)
