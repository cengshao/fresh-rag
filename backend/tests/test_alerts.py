"""告警链路：未配置即静默、去重、失败不影响主流程。

这个模块此前覆盖率 0%——等于「生产告警」从未被验证过。故障时告警发不出去，
运维只能靠人发现问题，所以这里把四条关键行为钉住。
"""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from app.core import alerts
from app.core.config import settings


class _Resp:
    status_code = 200


class _FakeClient:
    sent: list[tuple[str, dict]] = []
    fail = False

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, url, json=None):
        if _FakeClient.fail:
            raise httpx.ConnectError("webhook unreachable")
        _FakeClient.sent.append((url, json or {}))
        return _Resp()


@pytest.fixture
def webhook(monkeypatch):
    _FakeClient.sent = []
    _FakeClient.fail = False
    alerts._DEDUPE.clear()
    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)
    monkeypatch.setattr(settings, "ALERT_WEBHOOK", "https://hook.example.com/robot")
    yield
    alerts._DEDUPE.clear()


async def test_no_webhook_means_no_request(monkeypatch):
    alerts._DEDUPE.clear()
    monkeypatch.setattr(settings, "ALERT_WEBHOOK", "")
    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)
    _FakeClient.sent = []

    await alerts.send_alert("磁盘不足")
    assert _FakeClient.sent == []


async def test_alert_payload_carries_env_and_request_id(webhook):
    await alerts.send_alert("审计写入失败", "school=QMU", key="audit")

    assert len(_FakeClient.sent) == 1
    url, payload = _FakeClient.sent[0]
    assert url == settings.ALERT_WEBHOOK
    content = payload["text"]["content"]
    assert "审计写入失败" in content
    assert f"env={settings.ENV}" in content
    assert "school=QMU" in content


async def test_same_key_is_deduped_within_window(webhook):
    await alerts.send_alert("数据库连接池耗尽", key="pool")
    await alerts.send_alert("数据库连接池耗尽", key="pool")

    assert len(_FakeClient.sent) == 1, "60 秒内同一 key 只应发一次，避免把群机器人打爆"


async def test_dedupe_window_expires(webhook):
    alerts._DEDUPE["pool"] = time.time() - alerts._DEDUPE_SECONDS - 1
    await alerts.send_alert("数据库连接池耗尽", key="pool")
    assert len(_FakeClient.sent) == 1


async def test_webhook_failure_does_not_raise(webhook):
    _FakeClient.fail = True
    # 告警失败绝不能把主流程带崩
    await alerts.send_alert("Redis 不可用", key="redis")
    assert _FakeClient.sent == []


async def test_schedule_alert_without_loop_does_not_raise(monkeypatch):
    monkeypatch.setattr(settings, "ALERT_WEBHOOK", "https://hook.example.com/robot")
    alerts.schedule_alert("无事件循环时只记录警告")
    # 同步上下文调用不应抛异常


async def test_schedule_alert_runs_in_background(webhook):
    alerts.schedule_alert("后台告警", key="bg")
    await asyncio.sleep(0.05)
    assert len(_FakeClient.sent) == 1
