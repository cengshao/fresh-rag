"""生产 schema 守卫：没有版本记录必须拒绝启动。"""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.schema_guard import SchemaNotReady, expected_head, validate_schema


def test_expected_head_is_single():
    assert len(expected_head()) == 12


@pytest.mark.asyncio
async def test_validate_schema_rejects_empty_db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.connect() as conn:
            with pytest.raises(SchemaNotReady):
                await validate_schema(conn)
    finally:
        await engine.dispose()
