"""异步引擎与会话管理。"""

from __future__ import annotations

import os
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_connect_args: dict = {}
if settings.is_sqlite:
    _connect_args = {"check_same_thread": False}

_pool_kwargs: dict = (
    {} if settings.is_sqlite else {"pool_size": settings.DB_POOL_SIZE, "max_overflow": 10}
)
# pytest-asyncio 每个用例可能使用不同事件循环；PostgreSQL 连接池跨 loop 复用会报
# "Future attached to a different loop"。CI 的 PostgreSQL 测试改用 NullPool。
if os.environ.get("TEST_DATABASE_URL"):
    _pool_kwargs = {"poolclass": NullPool}

engine: AsyncEngine = create_async_engine(
    settings.resolved_database_url,
    echo=settings.DB_ECHO,
    pool_pre_ping=True,
    future=True,
    connect_args=_connect_args,
    **_pool_kwargs,
)

if settings.is_sqlite:

    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_pragma(dbapi_conn, _record):  # pragma: no cover - 驱动级回调
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()


# 慢 SQL 日志：只在超阈值时输出，平时零成本。
# 没有它定位 N+1 只能靠猜，有它就能直接看到是哪条语句慢。
if settings.SLOW_SQL_MS > 0:

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _before_cursor(conn, cursor, statement, parameters, context, executemany):
        context._query_start = time.perf_counter()

    @event.listens_for(engine.sync_engine, "after_cursor_execute")
    def _after_cursor(conn, cursor, statement, parameters, context, executemany):
        start = getattr(context, "_query_start", None)
        if start is None:
            return
        elapsed_ms = (time.perf_counter() - start) * 1000
        if elapsed_ms >= settings.SLOW_SQL_MS:
            # 只截断不脱敏：参数可能含敏感值，日志不打印 parameters
            logger.warning("慢 SQL %.0fms: %s", elapsed_ms, " ".join(statement.split())[:300])


SessionFactory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionFactory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


@asynccontextmanager
async def session_scope() -> AsyncGenerator[AsyncSession, None]:
    """后台任务使用，脱离请求生命周期。"""
    async with SessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def check_db() -> bool:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.error("数据库连通性检查失败: %s", exc)
        return False
