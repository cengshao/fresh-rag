"""限流与客户端 IP 解析：XFF 只在受信代理后生效。

回归背景：历史实现直接采信 ``X-Forwarded-For`` 第一段作为限流键，
任意客户端每次换一个伪造头即可绕开限流（登录爆破、问答刷量）。
"""

from __future__ import annotations

import time

from starlette.requests import Request

from app.core import limiter
from app.core.config import settings
from app.core.netutil import is_trusted_proxy, resolve_client_ip


def make_request(
    client: tuple[str, int] | None = ("203.0.113.9", 5000),
    headers: dict[str, str] | None = None,
) -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/public/schools",
        "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
        "client": client,
        "scheme": "http",
        "server": ("testserver", 80),
        "query_string": b"",
    }
    return Request(scope)


def test_xff_ignored_without_trusted_proxy(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXIES", "")
    request = make_request(headers={"x-forwarded-for": "1.1.1.1"})
    assert resolve_client_ip(request) == "203.0.113.9"
    assert limiter._client_key(request) == "ip:203.0.113.9"


def test_xff_used_only_from_trusted_proxy(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXIES", "10.0.0.0/8")
    trusted = make_request(
        client=("10.0.0.5", 5000),
        headers={"x-forwarded-for": "198.51.100.7, 10.0.0.5"},
    )
    untrusted = make_request(
        client=("203.0.113.9", 5000),
        headers={"x-forwarded-for": "198.51.100.7"},
    )
    assert limiter._client_key(trusted) == "ip:198.51.100.7"
    assert limiter._client_key(untrusted) == "ip:203.0.113.9"


def test_broken_proxy_config_is_not_trusted():
    assert is_trusted_proxy("10.0.0.1", ["not-an-ip"]) is False
    assert is_trusted_proxy("10.0.0.1", ["10.0.0.0/8"]) is True
    assert is_trusted_proxy("", ["10.0.0.0/8"]) is False


def test_token_key_is_hashed():
    from app.core.security import create_token

    token = create_token("user-1", "access", {"scope": "admin"})
    request = make_request(headers={"authorization": f"Bearer {token}"})
    key = limiter._client_key(request)
    assert key.startswith("tok:")
    assert token[:16] not in key
    assert len(key) == len("tok:") + 16


def test_forged_bearer_falls_back_to_ip():
    # 未通过验签的 Bearer 不能单独成桶，否则每请求换一个随机串就能绕过限流
    request = make_request(
        headers={"authorization": "Bearer abcdefghijklmnopqrstuvwxyz0123456789"}
    )
    assert limiter._client_key(request) == "ip:203.0.113.9"


async def test_rate_limit_returns_429(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    monkeypatch.setattr(settings, "CHAT_RATE_LIMIT_PER_MINUTE", 1)
    limiter._memory_hits.clear()

    first = await client.get("/api/v1/public/schools")
    second = await client.get("/api/v1/public/schools")

    assert first.status_code == 200
    assert second.status_code == 429
    # 按窗口余量返回，落在 1..60 秒之间
    retry_after = int(second.headers.get("Retry-After", "0"))
    assert 1 <= retry_after <= limiter.WINDOW_SECONDS
    limiter._memory_hits.clear()


def test_expired_buckets_are_swept(monkeypatch):
    """进程内限流桶若不回收，长期运行会持续占用内存。"""
    limiter._memory_hits.clear()
    limiter._memory_hits["ip:stale"].append(time.time() - 3600)
    limiter._memory_hits["ip:fresh"].append(time.time())
    monkeypatch.setattr(limiter, "_last_sweep", 0.0)

    limiter._sweep(time.time())

    assert "ip:stale" not in limiter._memory_hits
    assert "ip:fresh" in limiter._memory_hits
    limiter._memory_hits.clear()


async def test_redis_outage_falls_back_without_reconnect_storm(monkeypatch):
    """Redis 挂掉时应立即退化为进程内计数，且在退避期内不再反复建连。"""
    import redis.asyncio as aioredis

    from app.core import limiter

    attempts = {"n": 0}

    def _boom(*args, **kwargs):
        attempts["n"] += 1
        raise RuntimeError("redis down")

    monkeypatch.setattr(aioredis, "from_url", _boom)
    monkeypatch.setattr(settings, "REDIS_URL", "redis://127.0.0.1:6399/0")
    monkeypatch.setattr(limiter, "_redis", None)
    monkeypatch.setattr(limiter, "_redis_retry_at", 0.0)
    monkeypatch.setattr(limiter, "_last_degrade_log", 0.0)
    limiter._memory_hits.clear()

    assert await limiter._allowed("ip:test-outage", 5) is True
    assert await limiter._allowed("ip:test-outage", 5) is True
    # 退避期内不重连：两次请求只尝试了一次
    assert attempts["n"] == 1
    assert limiter._redis_retry_at > 0

    limiter._memory_hits.clear()
    monkeypatch.setattr(limiter, "_redis_retry_at", 0.0)


async def test_chat_readonly_does_not_consume_stream_quota(monkeypatch):
    """回归：只读 chat 接口(presets/sessions...)不得挤占 /chat/stream 的提问配额。

    历史实现把整个 /chat 前缀按 20 次/分钟共桶计数，页面加载 presets + 切换
    会话即可耗尽配额，导致正常提问返回 429，前端统一显示"服务不可用"。
    """
    from starlette.responses import Response

    from app.core.limiter import RateLimitMiddleware

    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "CHAT_RATE_LIMIT_PER_MINUTE", 2)
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 240)
    monkeypatch.setattr(settings, "REDIS_URL", "")
    monkeypatch.setattr(limiter, "_redis", None)
    limiter._memory_hits.clear()

    def req(path: str) -> Request:
        return Request(
            {
                "type": "http",
                "method": "POST" if path.endswith("/stream") else "GET",
                "path": path,
                "headers": [],
                "client": ("203.0.113.77", 5000),
                "scheme": "http",
                "server": ("testserver", 80),
                "query_string": b"",
            }
        )

    async def ok(_request):
        return Response(status_code=200)

    mw = RateLimitMiddleware(app=ok)

    # 只读接口调用 30 次（远超提问阈值 2），均放行
    for _ in range(30):
        resp = await mw.dispatch(req("/api/v1/student/chat/presets"), ok)
        assert resp.status_code == 200

    # 提问桶独立：前 2 次放行，第 3 次 429
    stream = "/api/v1/student/chat/stream"
    assert (await mw.dispatch(req(stream), ok)).status_code == 200
    assert (await mw.dispatch(req(stream), ok)).status_code == 200
    limited = await mw.dispatch(req(stream), ok)
    assert limited.status_code == 429
    assert 1 <= int(limited.headers.get("Retry-After", "0")) <= limiter.WINDOW_SECONDS
    limiter._memory_hits.clear()
