"""轻量列补齐：仅为开发库与升级场景服务。

正式环境应使用 Alembic（`alembic upgrade head`）。此处的存在意义是：
老版本数据库已经建过表，`create_all` 不会补新列，直接启动会在查询时报
"no such column"。这里对少量已知新增列做幂等补齐，避免开发/演示环境
必须整库重建。

只处理"新增可空列或带默认值的列"，不做类型变更与数据迁移。
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.logging import get_logger

logger = get_logger(__name__)

# (表名, 列名, 列定义)
COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("students", "consent_version", "VARCHAR(20) NOT NULL DEFAULT ''"),
    ("notices", "scope", "VARCHAR(20) NOT NULL DEFAULT 'school'"),
    ("chat_messages", "actions", "JSON"),
    ("chat_messages", "resolved_action", "VARCHAR(40) NOT NULL DEFAULT ''"),
    ("schools", "template_key", "VARCHAR(40) NOT NULL DEFAULT 'template'"),
)


async def _existing_columns(conn: AsyncConnection, table: str) -> set[str]:
    dialect = conn.dialect.name
    if dialect == "sqlite":
        rows = (await conn.execute(text(f"PRAGMA table_info({table})"))).fetchall()
        return {str(r[1]) for r in rows}
    rows = (
        await conn.execute(
            text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = :t"
            ),
            {"t": table},
        )
    ).fetchall()
    return {str(r[0]) for r in rows}


async def ensure_columns(conn: AsyncConnection) -> None:
    for table, column, ddl in COLUMNS:
        try:
            existing = await _existing_columns(conn, table)
            if not existing or column in existing:
                continue
            await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
            logger.info("补齐列 %s.%s", table, column)
        except Exception as exc:  # 单列失败不阻断启动
            logger.warning("补齐列失败 %s.%s: %s", table, column, exc)
