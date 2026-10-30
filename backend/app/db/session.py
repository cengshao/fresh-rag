"""异步引擎与会话管理。"""

from __future__ import annotations

import os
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
