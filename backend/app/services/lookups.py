"""跨服务复用的轻量字典查询。"""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Department


async def load_department_names(
    db: AsyncSession, department_ids: Iterable[uuid.UUID | None]
) -> dict[uuid.UUID, str]:
    """一次性把院系 ID 映射成名称，避免各服务重复写同一段查询。"""
    ids = {item for item in department_ids if item}
    if not ids:
        return {}
    rows = (
        await db.execute(select(Department.id, Department.name).where(Department.id.in_(ids)))
    ).all()
    return {row[0]: row[1] for row in rows}
