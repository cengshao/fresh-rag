"""高危删除的回收站快照与恢复。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import DateTime, Uuid
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.models import Faq, MapPoint, MapRoute, Notice, RecycleBinEntry

ENTITY_MODELS: dict[str, Any] = {
    "map_points": MapPoint,
    "map_routes": MapRoute,
    "notices": Notice,
    "faqs": Faq,
}

ENTITY_LABELS = {
    "map_points": "地图点位",
    "map_routes": "推荐路线",
    "notices": "公告",
    "faqs": "常见问题",
}


def entity_display_name(obj: Any) -> str:
    for field in ("name", "title", "question"):
        value = getattr(obj, field, "")
        if value:
            return str(value)[:160]
    return "未命名"


async def snapshot_for_delete(
    db: AsyncSession, obj: Any, *, deleted_by: str = ""
) -> RecycleBinEntry:
    """在硬删除前把整行字段存入回收站，恢复时按原 ID 写回。"""
    table = obj.__tablename__
    if table not in ENTITY_MODELS:
        raise ValidationError(f"{table} 暂不支持回收站")
    payload = {
        column.name: getattr(obj, column.name)
        for column in obj.__table__.columns
        if hasattr(obj, column.name)
    }
    entry = RecycleBinEntry(
        school_id=obj.school_id,
        campus_id=getattr(obj, "campus_id", None),
        entity=table,
        label=ENTITY_LABELS.get(table, table),
        item_id=str(obj.id),
        name=entity_display_name(obj),
        payload=jsonable_encoder(payload),
        deleted_by=deleted_by,
    )
    db.add(entry)
    await db.flush()
    return entry


def restore_kwargs(entry: RecycleBinEntry) -> tuple[Any, dict[str, Any]]:
    model = ENTITY_MODELS.get(entry.entity)
    if model is None:
        raise ValidationError("该类型暂不支持恢复")
    data: dict[str, Any] = {}
    columns = {column.name: column for column in model.__table__.columns}
    for key, value in (entry.payload or {}).items():
        column = columns.get(key)
        if column is None:
            continue
        if value is not None and isinstance(column.type, Uuid):
            data[key] = uuid.UUID(str(value))
        elif value is not None and isinstance(column.type, DateTime):
            data[key] = datetime.fromisoformat(str(value))
        else:
            data[key] = value
    return model, data
