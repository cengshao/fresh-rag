"""审计降级落盘与病毒扫描回退。

这两条都是「出事时才生效」的路径：审计库写不进去要留痕、ClamAV 挂了要按配置
决定放行还是拒收。此前 file_scan 47%、audit 72%，正是这些分支没被验证。
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.db.session import session_scope
from app.models import AuditLog
from app.services import audit as audit_service
from app.services import file_scan
from app.services.file_scan import FileScanError, scan_upload

pytestmark = pytest.mark.asyncio


class _BoomDB:
    """execute 必定失败，用于触发审计降级。"""

    def add(self, obj):
        pass

    async def execute(self, *args, **kwargs):
        raise RuntimeError("audit table unavailable")


def _fallback_file() -> Path:
    return Path(settings.LOG_DIR) / "audit-failed.jsonl"


def _cleanup():
    _fallback_file().unlink(missing_ok=True)


async def test_scan_skipped_when_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "FILE_SCAN_ENABLED", False)
    path = tmp_path / "a.txt"
    path.write_bytes(b"hello")

    await scan_upload(path)
    assert path.exists(), "未开启扫描时不应删除文件"


async def test_virus_found_removes_file(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "FILE_SCAN_ENABLED", True)

    def _found(_path):
        raise FileScanError("文件安全扫描未通过")

    monkeypatch.setattr(file_scan, "_clamd_scan", _found)
    path = tmp_path / "b.txt"
    path.write_bytes(b"x")

    with pytest.raises(FileScanError):
        await scan_upload(path)
    assert not path.exists(), "命中病毒必须删除文件"


async def test_scan_outage_fail_closed_removes_file(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "FILE_SCAN_ENABLED", True)
    monkeypatch.setattr(settings, "FILE_SCAN_FAIL_CLOSED", True)

    def _down(_path):
        raise ConnectionError("clamd unreachable")

    monkeypatch.setattr(file_scan, "_clamd_scan", _down)
    path = tmp_path / "c.txt"
    path.write_bytes(b"x")

    with pytest.raises(FileScanError):
        await scan_upload(path)
    assert not path.exists(), "fail-closed 时未知文件不能落库"


async def test_scan_outage_fail_open_keeps_file(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "FILE_SCAN_ENABLED", True)
    monkeypatch.setattr(settings, "FILE_SCAN_FAIL_CLOSED", False)

    def _down(_path):
        raise ConnectionError("clamd unreachable")

    monkeypatch.setattr(file_scan, "_clamd_scan", _down)
    path = tmp_path / "d.txt"
    path.write_bytes(b"x")

    await scan_upload(path)
    assert path.exists(), "fail-open 配置下应放行并保留文件"


async def test_audit_write_failure_falls_back_to_disk(monkeypatch):
    _cleanup()
    alerts: list[str] = []
    monkeypatch.setattr(
        "app.core.alerts.schedule_alert",
        lambda title, detail="", key="": alerts.append(title),
    )

    await audit_service.log_action(
        _BoomDB(),
        action="update_student",
        module="student",
        target="2026010101",
        detail={"field": "phone"},
        school_id=uuid.uuid4(),
    )

    fallback = _fallback_file()
    assert fallback.is_file(), "审计写库失败必须落盘留痕"
    record = json.loads(fallback.read_text(encoding="utf-8").splitlines()[0])
    assert record["action"] == "update_student"
    assert record["module"] == "student"
    assert record["detail"] == {"field": "phone"}
    assert "audit table unavailable" in record["error"]
    assert alerts and alerts[0] == "审计日志写入失败"
    _cleanup()


async def test_replay_writes_back_and_clears_file(prepared_db):
    _cleanup()
    fallback = _fallback_file()
    fallback.parent.mkdir(parents=True, exist_ok=True)
    good = {
        "ts": "2026-11-01T10:00:00+00:00",
        "action": "replay_me",
        "module": "student",
        "target": "2026010101",
        "school_id": "",
        "school_name": "",
        "user_id": "",
        "username": "admin",
        "actor_type": "admin",
        "ip": "10.0.0.1",
        "user_agent": "pytest",
        "detail": {"k": "v"},
    }
    fallback.write_text(
        json.dumps(good, ensure_ascii=False) + "\n" + "{ this is not json }\n",
        encoding="utf-8",
    )

    async with session_scope() as db:
        written = await audit_service.replay_failed_audits(db)
        assert written == 1, "坏行应被跳过，好行补写回库"
        total = (
            await db.execute(
                select(func.count()).select_from(AuditLog).where(AuditLog.action == "replay_me")
            )
        ).scalar_one()
        assert total == 1

    assert not fallback.exists(), "全部补写成功后应清空降级文件"


async def test_replay_without_file_is_noop(prepared_db):
    _cleanup()
    async with session_scope() as db:
        assert await audit_service.replay_failed_audits(db) == 0
