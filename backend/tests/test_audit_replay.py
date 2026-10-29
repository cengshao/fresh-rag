"""审计降级文件回放。"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

pytestmark = pytest.mark.asyncio


async def test_replay_failed_audits(client, tmp_path, monkeypatch):
    from app.core.config import settings
    from app.db.session import session_scope
    from app.models import AuditLog
    from app.services.audit import replay_failed_audits

    monkeypatch.setattr(settings, "LOG_DIR", str(tmp_path))
    path = tmp_path / "audit-failed.jsonl"
    path.write_text(
        json.dumps(
            {
                "ts": "2026-10-29T12:00:00+00:00",
                "action": "export",
                "module": "report",
                "target": "测试导出",
                "school_id": "",
                "username": "tester",
                "detail": {"count": 1},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    async with session_scope() as db:
        replayed = await replay_failed_audits(db)
    assert replayed == 1
    assert not path.exists()

    async with session_scope() as db:
        row = (
            await db.execute(
                select(AuditLog).where(AuditLog.target == "测试导出").limit(1)
            )
        ).scalar_one()
    assert row.action == "export"
    assert row.username == "tester"
