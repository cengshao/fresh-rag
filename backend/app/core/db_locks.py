"""数据库行级锁辅助。

SQLite 是单写者语义，直接跳过；PostgreSQL 用 ``SELECT ... FOR UPDATE``
串行化同一学生/同一时段的“先查后写”，避免并发下产生重复申请、重复床位等脏数据。
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def lock_row(db: AsyncSession, model: Any, row_id: uuid.UUID) -> None:
    bind = db.bind
    if bind is None or bind.dialect.name != "postgresql":
        return
    await db.execute(select(model.id).where(model.id == row_id).with_for_update())
