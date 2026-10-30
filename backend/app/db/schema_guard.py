"""生产 schema 守卫：只认 Alembic 版本，不在应用启动时隐式建表。"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncConnection

from alembic.config import Config
from alembic.script import ScriptDirectory
from app.core.config import BASE_DIR
from app.core.logging import get_logger

logger = get_logger(__name__)
BASELINE_REVISION = "5257d8a9ea10"


class SchemaNotReady(RuntimeError):
    """数据库结构与代码版本不一致，生产必须拒绝启动。"""


def expected_head() -> str:
    config = Config(str(BASE_DIR / "alembic.ini"))
    # alembic.ini 里的 script_location 是相对路径，进程 cwd 不在 backend 时会找错目录
    config.set_main_option("script_location", str(BASE_DIR / "alembic"))
    script = ScriptDirectory.from_config(config)
    heads = script.get_heads()
    if len(heads) != 1:
        raise SchemaNotReady(f"Alembic 存在多个 head：{heads}")
    return heads[0]


async def current_revision(conn: AsyncConnection) -> str | None:
    tables = await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names())
    if "alembic_version" not in tables:
        return None
    row = (await conn.execute(text("SELECT version_num FROM alembic_version"))).first()
    return str(row[0]) if row else None


async def validate_schema(conn: AsyncConnection) -> str:
    head = expected_head()
    current = await current_revision(conn)
    if current is None:
        raise SchemaNotReady(
            "数据库没有 Alembic 版本记录：请先执行 python -m app.cli db-upgrade"
        )
    if current != head:
        raise SchemaNotReady(
            f"数据库版本 {current} 落后于代码版本 {head}：请先执行 alembic upgrade head"
        )
    return current


async def has_business_tables(conn: AsyncConnection) -> bool:
    tables = await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names())
    return "users" in tables and "schools" in tables


def alembic_ini() -> Path:
    return BASE_DIR / "alembic.ini"
