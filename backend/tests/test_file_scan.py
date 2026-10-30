from pathlib import Path

import pytest

from app.core.config import settings
from app.services.file_scan import FileScanError, scan_upload


@pytest.mark.asyncio
async def test_scan_disabled_is_noop(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "FILE_SCAN_ENABLED", False)
    target = tmp_path / "safe.txt"
    target.write_text("hello")
    await scan_upload(target)
    assert target.exists()


@pytest.mark.asyncio
async def test_scan_failure_deletes_file(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "FILE_SCAN_ENABLED", True)
    monkeypatch.setattr(settings, "FILE_SCAN_FAIL_CLOSED", True)

    def _infected(_path: Path) -> None:
        raise FileScanError("文件安全扫描未通过")

    monkeypatch.setattr("app.services.file_scan._clamd_scan", _infected)
    target = tmp_path / "infected.bin"
    target.write_bytes(b"x")
    with pytest.raises(FileScanError):
        await scan_upload(target)
    assert not target.exists()
