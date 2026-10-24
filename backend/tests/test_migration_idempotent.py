"""迁移幂等性：重复执行不报错，缺列能被检查出来。

回归背景：项目同时存在 `create_all` + 启动补列 + alembic 三条路径。
老库先被 `light_migrate` 补过列，再跑 `alembic upgrade head` 会 duplicate column。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.base import Base
from app.db.dbcheck import audit_schema
from app.db.light_migrate import ensure_columns, pending_columns

MIGRATION_FILE = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "9a1c7f2e4b33_campus_map_bounds.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("campus_map_bounds_migration", MIGRATION_FILE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_missing_columns_pure():
    module = _load_migration()
    assert module.missing_columns(set()) == list(module._COLUMNS)
    assert module.missing_columns({"map_min_lng", "map_min_lat"}) == ["map_max_lng", "map_max_lat"]
    assert module.missing_columns(set(module._COLUMNS)) == []


def test_alembic_upgrade_is_idempotent():
    """列已存在时第二次 upgrade 必须跳过，而不是抛 duplicate column。"""
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    module = _load_migration()
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE campuses (id VARCHAR(32) PRIMARY KEY)"))
        context = MigrationContext.configure(conn)
        with Operations.context(context):
            module.upgrade()
        with Operations.context(context):
            module.upgrade()
        columns = {col["name"] for col in sa.inspect(conn).get_columns("campuses")}
    assert set(module._COLUMNS) <= columns


async def test_ensure_columns_is_idempotent():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE TABLE campuses (id VARCHAR(32) PRIMARY KEY)"))
            applied = await ensure_columns(conn)
            assert ("campuses", "map_min_lng") in applied

            again = await ensure_columns(conn)
            assert again == []
            assert await pending_columns(conn) == []
    finally:
        await engine.dispose()


async def test_audit_schema_reports_missing():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE TABLE campuses (id VARCHAR(32) PRIMARY KEY)"))
            audit = await audit_schema(conn)
        assert audit.ok is False
        assert "campuses" in audit.missing_columns
        assert "name" in audit.missing_columns["campuses"]
        assert "schools" in audit.missing_tables
        assert "schema 存在差异" in audit.summary()
    finally:
        await engine.dispose()


async def test_audit_schema_ok_after_create_all():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            audit = await audit_schema(conn)
        assert audit.ok is True, audit.summary()
    finally:
        await engine.dispose()
