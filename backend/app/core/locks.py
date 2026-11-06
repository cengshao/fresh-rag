"""跨进程互斥锁。

PostgreSQL 用**事务级** advisory lock：commit/rollback 时自动释放，不会因为
忘记 unlock 或连接归还池而把锁泄漏出去（会话级 `pg_advisory_lock` 有这个问题）。
SQLite 是本地单进程部署，用进程内 asyncio 锁即可。

拿不到锁一律返回 False，由调用方决定"跳过本轮"，不要阻塞等待——后台任务
下一轮会再来，阻塞只会把 worker 堆死。
"""

from __future__ import annotations

import asyncio
from collections import defaultdict

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger

logger = get_logger(__name__)

_local_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)


def _is_pg(db: AsyncSession) -> bool:
    bind = db.bind
    return bind is not None and bind.dialect.name == "postgresql"


async def try_lock(db: AsyncSession, key: int) -> bool:
    """尝试加锁，拿不到返回 False。PG 分支无需显式释放。"""
    if _is_pg(db):
        try:
            row = await db.execute(
                text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": int(key)}
            )
            return bool(row.scalar())
        except Exception as exc:  # noqa: BLE001 - 加锁失败不应让任务整体崩溃
            logger.warning("advisory lock 获取失败，跳过本轮: %s", exc)
            return False

    lock = _local_locks[key]
    if lock.locked():
        return False
    await lock.acquire()
    return True


async def unlock(db: AsyncSession, key: int) -> None:
    """仅 SQLite 分支需要；PG 的锁随事务结束自动释放。"""
    if _is_pg(db):
        return
    lock = _local_locks.get(key)
    if lock is not None and lock.locked():
        lock.release()
