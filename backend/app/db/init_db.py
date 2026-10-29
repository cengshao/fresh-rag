"""建表、向量表初始化与种子数据。"""

from __future__ import annotations

from sqlalchemy import text

from app.core.config import settings
from app.core.logging import get_logger
from app.db.base import Base
from app.db.session import engine, session_scope
from app.rag.store import get_vector_store

logger = get_logger(__name__)


async def reset_db() -> None:
    """清空全部业务表与向量表（多校改造后用于从零开始）。"""
    import app.models  # noqa: F401  确保所有表注册到 metadata

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.execute(text("DROP TABLE IF EXISTS rag_vectors"))
    logger.warning("数据库已清空")


async def init_db(reset: bool = False) -> None:
    import app.models  # noqa: F401  确保所有表注册到 metadata

    if settings.schema_mode != "dev-auto":
        if reset:
            raise RuntimeError("生产 schema 模式不允许 reset，请先停服并手工执行迁移")
        from app.db.schema_guard import validate_schema

        async with engine.connect() as conn:
            revision = await validate_schema(conn)
        # pgvector 表不属于业务 ORM，单独幂等初始化（仍不建业务表）
        if settings.vector_backend == "pgvector":
            try:
                async with engine.begin() as conn:
                    await get_vector_store().init_schema(conn)
            except Exception as exc:
                logger.error("向量表初始化失败: %s", exc)
        logger.info("schema 校验通过 revision=%s mode=%s", revision, settings.schema_mode)
        return

    if reset:
        await reset_db()

    async with engine.begin() as conn:
        if not settings.is_sqlite:
            try:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            except Exception as exc:
                logger.warning("pgvector 扩展不可用，向量检索将退化: %s", exc)
        await conn.run_sync(Base.metadata.create_all)

    from app.db.light_migrate import ensure_columns

    async with engine.begin() as conn:
        applied = await ensure_columns(conn)
    if applied:
        # 出现这条日志说明模型与迁移脚本已漂移，正式环境应执行 alembic upgrade head
        logger.info("启动时补齐 %s 列：%s", len(applied), ", ".join(f"{t}.{c}" for t, c in applied))

    if settings.vector_backend == "pgvector":
        try:
            async with engine.begin() as conn:
                await get_vector_store().init_schema(conn)
        except Exception as exc:
            logger.error("向量表初始化失败: %s", exc)

    if settings.SEED_ON_STARTUP or reset:
        from app.db.seed import seed_baseline

        async with session_scope() as db:
            await seed_baseline(db)

    logger.info("数据库初始化完成 backend=%s", settings.vector_backend)


async def drop_all() -> None:  # 仅供测试
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
