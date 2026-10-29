"""令牌吊销表（jti 黑名单）。

访问令牌是无状态的，改密只能让 access token 因 ``pv`` 变化而失效；
刷新令牌如果不落吊销表，改密后仍能换出新 access token，等于改密无效。

实现取舍：
- Redis 可用时用 ``SETEX jti:<jti>``，多 worker 共享；
- 无 Redis 时退化为进程内字典（单机开发足够），并在首次降级时告警；
- TTL 取令牌剩余有效期，过期即自动消失，不需要额外的清理任务。
"""

from __future__ import annotations

import time

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_REDIS = None
_REDIS_FAILED = False
_MEMORY: dict[str, float] = {}
_LAST_SWEEP = 0.0
_SWEEP_INTERVAL = 300


async def _get_redis():
    global _REDIS, _REDIS_FAILED
    if _REDIS_FAILED or not settings.REDIS_URL:
        return None
    if _REDIS is not None:
        return _REDIS
    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(
            settings.REDIS_URL, encoding="utf-8", decode_responses=True
        )
        await client.ping()
        _REDIS = client
        logger.info("令牌吊销表使用 Redis 后端")
    except Exception as exc:  # 连接失败不应阻断启动
        _REDIS_FAILED = True
        logger.warning("Redis 不可用，令牌吊销退化为进程内模式（多 worker 不共享）: %s", exc)
        return None
    return _REDIS


def _sweep(now: float) -> None:
    global _LAST_SWEEP
    if now - _LAST_SWEEP < _SWEEP_INTERVAL:
        return
    _LAST_SWEEP = now
    for key, expire_at in list(_MEMORY.items()):
        if expire_at <= now:
            _MEMORY.pop(key, None)


def _key(jti: str) -> str:
    return f"jti:{jti}"


async def revoke(jti: str | None, ttl_seconds: int) -> None:
    """把一个 jti 加入黑名单，ttl 取令牌剩余有效期（至少 1 秒）。"""
    if not jti:
        return
    ttl = max(1, min(int(ttl_seconds), 8 * 24 * 3600))
    redis = await _get_redis()
    if redis is not None:
        try:
            await redis.setex(_key(jti), ttl, "1")
            return
        except Exception as exc:
            logger.warning("写入 Redis 吊销表失败，退化为进程内: %s", exc)
    now = time.time()
    _sweep(now)
    _MEMORY[jti] = now + ttl


async def is_revoked(jti: str | None) -> bool:
    if not jti:
        return False
    redis = await _get_redis()
    if redis is None and settings.REDIS_REQUIRED:
        # 无法确认吊销状态时选择拒绝，避免登出令牌继续可用
        logger.error("Redis 不可用且 REDIS_REQUIRED=true，保守拒绝令牌")
        return True
    if redis is not None:
        try:
            return bool(await redis.exists(_key(jti)))
        except Exception as exc:
            logger.warning("读取 Redis 吊销表失败，退化为进程内: %s", exc)
    now = time.time()
    expire_at = _MEMORY.get(jti)
    if expire_at is None:
        return False
    if expire_at <= now:
        _MEMORY.pop(jti, None)
        return False
    return True


def reset_memory_store() -> None:
    """测试辅助：清空进程内吊销表。"""
    _MEMORY.clear()
