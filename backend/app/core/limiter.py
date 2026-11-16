"""接口限流：Redis 可用时用共享计数，否则退化为进程内滑动窗口（单机部署足够）。"""

from __future__ import annotations

import hashlib
import time
from collections import defaultdict, deque

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import settings
from app.core.logging import get_logger
from app.core.netutil import resolve_client_ip
from app.core.security import decode_token

logger = get_logger(__name__)

_EXEMPT_PREFIXES = ("/docs", "/openapi", "/redoc", "/healthz", "/readyz")
# 只有真正调用大模型的流式提问走严格阈值；/chat 下的 presets/sessions/
# suggestions/feedback 都是轻量只读接口，和提问共用 20 次桶会被页面初始化与
# 会话切换迅速耗尽，导致正常提问被误判为限流。
_CHAT_STREAM_PATH = "/chat/stream"

WINDOW_SECONDS = 60
_SWEEP_INTERVAL = 300

_memory_hits: dict[str, deque[float]] = defaultdict(deque)
_last_sweep = 0.0
_redis = None
# Redis 故障后的退避：避免每个请求都重新建连 + ping，故障时把延迟叠到每个请求上
_redis_retry_at = 0.0
_REDIS_RETRY_SECONDS = 30
# 降级日志去重，避免 Redis 挂掉后刷满日志
_last_degrade_log = 0.0
_DEGRADE_LOG_SECONDS = 60


def _sweep(now: float, window: int = WINDOW_SECONDS) -> None:
    """回收过期桶：进程内限流的 key 来自 IP/token，不清理会只增不减。"""
    global _last_sweep
    if now - _last_sweep < _SWEEP_INTERVAL:
        return
    _last_sweep = now
    stale = [k for k, dq in _memory_hits.items() if not dq or now - dq[-1] > window]
    for key in stale:
        _memory_hits.pop(key, None)


async def _get_redis():
    global _redis, _redis_retry_at
    if not settings.REDIS_URL:
        return None
    if _redis is not None:
        return _redis
    now = time.time()
    if now < _redis_retry_at:
        return None
    try:
        import redis.asyncio as aioredis

        _redis = aioredis.from_url(settings.REDIS_URL, encoding="utf-8", decode_responses=True)
        await _redis.ping()
        logger.info("限流使用 Redis 后端")
    except Exception as exc:  # 连接失败不应阻断启动
        _redis = None
        _redis_retry_at = now + _REDIS_RETRY_SECONDS
        logger.warning(
            "Redis 不可用，限流退化为进程内模式（%ss 内不再重试）: %s",
            _REDIS_RETRY_SECONDS,
            exc,
        )
    return _redis


def _log_degrade(exc: Exception) -> None:
    """Redis 计数失败只在每分钟记一条，避免故障期间日志被刷爆。"""
    global _last_degrade_log
    now = time.time()
    if now - _last_degrade_log < _DEGRADE_LOG_SECONDS:
        return
    _last_degrade_log = now
    logger.warning(
        "Redis 限流计数失败，本次请求退化为进程内计数（多 worker 下计数不共享）: %s", exc
    )


def _client_key(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        token = auth[7:].strip()
        # 只有签名校验通过的令牌才单独成桶；否则随便填一个 Bearer 就能无限换桶
        if decode_token(token, expect="access") is not None:
            digest = hashlib.sha256(token.encode()).hexdigest()[:16]
            return f"tok:{digest}"
    return f"ip:{resolve_client_ip(request)}"


async def _allowed(key: str, limit: int, window: int = WINDOW_SECONDS) -> bool:
    redis = await _get_redis()
    if redis is None and settings.REDIS_REQUIRED:
        logger.error("Redis 不可用且 REDIS_REQUIRED=true，拒绝请求")
        return False
    if redis is not None:
        try:
            pipe = redis.pipeline()
            bucket = f"rl:{key}:{int(time.time()) // window}"
            pipe.incr(bucket)
            pipe.expire(bucket, window + 2)
            count = (await pipe.execute())[0]
            return int(count) <= limit
        except Exception as exc:
            _log_degrade(exc)
    now = time.time()
    _sweep(now, window)
    dq = _memory_hits[key]
    while dq and now - dq[0] > window:
        dq.popleft()
    if len(dq) >= limit:
        return False
    dq.append(now)
    return True


async def allow(key: str, limit: int, window: int = WINDOW_SECONDS) -> bool:
    """业务端点复用的窗口限流：与全局中间件共用同一套桶。

    用于「按业务键限流」的场景，例如激活接口按 IP + 学号计数，
    避免全局限流被同一 IP 的其它请求稀释。
    """
    return await _allowed(f"biz:{key}", limit, window)


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not settings.RATE_LIMIT_ENABLED:
            return await call_next(request)
        path = request.url.path
        if request.method == "OPTIONS" or any(path.startswith(p) for p in _EXEMPT_PREFIXES):
            return await call_next(request)
        # 静态文件与文档不参与计数
        if "." in path.rsplit("/", 1)[-1]:
            return await call_next(request)

        is_chat_stream = path.endswith(_CHAT_STREAM_PATH)
        limit = (
            settings.CHAT_RATE_LIMIT_PER_MINUTE
            if is_chat_stream
            else settings.RATE_LIMIT_PER_MINUTE
        )
        # 提问与普通请求分桶计数，避免加载快捷问题/历史会话挤占提问配额。
        bucket_key = f"chatstream:{_client_key(request)}" if is_chat_stream else _client_key(request)
        if not await _allowed(bucket_key, limit):
            # 告诉客户端窗口还剩多久，比固定 30 秒更准确
            retry_after = max(1, int(WINDOW_SECONDS - time.time() % WINDOW_SECONDS))
            return JSONResponse(
                status_code=429,
                content={"code": "RATE_LIMITED", "message": "操作过于频繁，请稍后再试"},
                headers={"Retry-After": str(retry_after)},
            )
        return await call_next(request)
