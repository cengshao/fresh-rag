"""回收站：查看、恢复与彻底删除。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_perms
from app.core.exceptions import ConflictError, NotFoundError
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import RecycleBinEntry, User
from app.services.audit import log_action
from app.services.recycle import restore_kwargs

router = APIRouter(prefix="/recycle-bin", tags=["管理端-回收站"])


def _out(entry: RecycleBinEntry) -> dict:
    return {
        "id": str(entry.id),
        "entity": entry.entity,
        "label": entry.label,
        "item_id": entry.item_id,
        "name": entry.name,
        "deleted_by": entry.deleted_by,
        "deleted_at": entry.created_at.isoformat() if entry.created_at else "",
    }


@router.get("", summary="回收站列表")
async def list_recycle_bin(
    limit: int = Query(100, ge=1, le=300),
    _: User = Depends(require_perms("school:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    if tenant.school_id is None:
        return {"items": []}
    rows = (
        await db.execute(
            select(RecycleBinEntry)
            .where(RecycleBinEntry.school_id == tenant.school_id)
            .order_by(RecycleBinEntry.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return {"items": [_out(entry) for entry in rows]}


@router.post("/{entry_id}/restore", summary="从回收站恢复")
async def restore_entry(
    entry_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_perms("school:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    entry = (
        await db.execute(
            select(RecycleBinEntry).where(
                RecycleBinEntry.id == entry_id,
                RecycleBinEntry.school_id == tenant.school_id,
            )
        )
    ).scalar_one_or_none()
    if entry is None:
        raise NotFoundError("回收站记录不存在")

    model, data = restore_kwargs(entry)
    exists = (
        await db.execute(select(model.id).where(model.id == data.get("id")))
    ).scalar_one_or_none()
    if exists is not None:
        raise ConflictError("原记录已存在，可能已被恢复或重建")

    entity, name = entry.entity, entry.name
    db.add(model(**data))
    await db.delete(entry)
    await log_action(
        db, action="restore", module="recycle", target=str(entry.item_id),
        detail={"entity": entity, "name": name},
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    return {"success": True, "entity": entity, "name": name}


@router.delete("/{entry_id}", summary="彻底删除")
async def purge_entry(
    entry_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_perms("school:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    entry = (
        await db.execute(
            select(RecycleBinEntry).where(
                RecycleBinEntry.id == entry_id,
                RecycleBinEntry.school_id == tenant.school_id,
            )
        )
    ).scalar_one_or_none()
    if entry is None:
        raise NotFoundError("回收站记录不存在")
    await log_action(
        db, action="purge", module="recycle", target=str(entry.item_id),
        detail={"entity": entry.entity, "name": entry.name},
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.delete(entry)
    await db.commit()
    return {"success": True}
