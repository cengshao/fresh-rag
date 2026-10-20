"""接口限流：Redis 可用时用共享计数，否则退化为进程内滑动窗口（单机部署足够）。"""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_EXEMPT_PREFIXES = ("/docs", "/openapi", "/redoc", "/healthz", "/readyz", "/uploads")
_CHAT_PATH_MARK = "/chat"

_memory_hits: dict[str, deque[float]] = defaultdict(deque)
_redis = None


async def _get_redis():
    global _redis
    if not settings.REDIS_URL:
        return None
    if _redis is None:
        try:
            import redis.asyncio as aioredis

            _redis = aioredis.from_url(settings.REDIS_URL, encoding="utf-8", decode_responses=True)
            await _redis.ping()
            logger.info("限流使用 Redis 后端")
        except Exception as exc:  # 连接失败不应阻断启动
            logger.warning("Redis 不可用，限流退化为进程内模式: %s", exc)
            _redis = None
    return _redis


def _client_key(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        return f"tok:{auth[-16:]}"
    forwarded = request.headers.get("x-forwarded-for", "")
    ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "unknown")
    return f"ip:{ip}"


async def _allowed(key: str, limit: int, window: int = 60) -> bool:
    redis = await _get_redis()
    if redis is not None:
        try:
            pipe = redis.pipeline()
            bucket = f"rl:{key}:{int(time.time()) // window}"
            pipe.incr(bucket)
            pipe.expire(bucket, window + 2)
            count = (await pipe.execute())[0]
            return int(count) <= limit
        except Exception:
            pass
    now = time.time()
    dq = _memory_hits[key]
    while dq and now - dq[0] > window:
        dq.popleft()
    if len(dq) >= limit:
        return False
    dq.append(now)
    return True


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

        limit = (
            settings.CHAT_RATE_LIMIT_PER_MINUTE
            if _CHAT_PATH_MARK in path
            else settings.RATE_LIMIT_PER_MINUTE
        )
        if not await _allowed(_client_key(request), limit):
            return JSONResponse(
                status_code=429,
                content={"code": "RATE_LIMITED", "message": "操作过于频繁，请稍后再试"},
                headers={"Retry-After": "30"},
            )
        return await call_next(request)
