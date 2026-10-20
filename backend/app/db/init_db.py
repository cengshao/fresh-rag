"""建表、向量表初始化与种子数据。"""

from __future__ import annotations

from sqlalchemy import text

from app.core.config import settings
from app.core.logging import get_logger
from app.db.base import Base
from app.db.session import engine, session_scope
from app.rag.store import get_vector_store

logger = get_logger(__name__)


async def init_db() -> None:
    import app.models  # noqa: F401  确保所有表注册到 metadata

    async with engine.begin() as conn:
        if not settings.is_sqlite:
            try:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            except Exception as exc:
                logger.warning("pgvector 扩展不可用，向量检索将退化: %s", exc)
        await conn.run_sync(Base.metadata.create_all)

    if settings.vector_backend == "pgvector":
        try:
            async with engine.begin() as conn:
                await get_vector_store().init_schema(conn)
        except Exception as exc:
            logger.error("向量表初始化失败: %s", exc)

    if settings.SEED_ON_STARTUP:
        from app.db.seed import run_seed

        async with session_scope() as db:
            await run_seed(db)

    logger.info("数据库初始化完成 backend=%s", settings.vector_backend)


async def drop_all() -> None:  # 仅供测试
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
