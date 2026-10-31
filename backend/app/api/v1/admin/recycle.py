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
from app.models import RecycleBinEntry, Student, User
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


@router.get("/soft-deleted", summary="软删除的学生与管理员账号")
async def list_soft_deleted(
    _: User = Depends(require_perms("school:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    if tenant.school_id is None:
        return {"items": []}
    students = (
        await db.execute(
            select(Student)
            .where(
                Student.school_id == tenant.school_id,
                Student.deleted_at.is_not(None),
            )
            .order_by(Student.deleted_at.desc())
            .limit(200)
        )
    ).scalars().all()
    users = (
        await db.execute(
            select(User)
            .where(
                User.school_id == tenant.school_id,
                User.deleted_at.is_not(None),
            )
            .order_by(User.deleted_at.desc())
            .limit(200)
        )
    ).scalars().all()
    items = [
        {
            "id": str(row.id),
            "kind": "student",
            "label": "新生",
            "name": f"{row.name}（{row.student_no}）",
            "deleted_at": row.deleted_at.isoformat() if row.deleted_at else "",
        }
        for row in students
    ] + [
        {
            "id": str(row.id),
            "kind": "user",
            "label": "管理员",
            "name": f"{row.name or row.username}（{row.username}）",
            "deleted_at": row.deleted_at.isoformat() if row.deleted_at else "",
        }
        for row in users
    ]
    items.sort(key=lambda item: item["deleted_at"], reverse=True)
    return {"items": items}


@router.post("/soft-deleted/{kind}/{item_id}/restore", summary="恢复软删除的学生/管理员")
async def restore_soft_deleted(
    kind: str,
    item_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_perms("school:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    if kind not in ("student", "user"):
        raise NotFoundError("不支持的恢复类型")
    row: Student | User | None
    if kind == "student":
        row = (
            await db.execute(
                select(Student).where(
                    Student.id == item_id,
                    Student.school_id == tenant.school_id,
                    Student.deleted_at.is_not(None),
                )
            )
        ).scalar_one_or_none()
    else:
        row = (
            await db.execute(
                select(User).where(
                    User.id == item_id,
                    User.school_id == tenant.school_id,
                    User.deleted_at.is_not(None),
                )
            )
        ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("记录不存在或未删除")
    row.deleted_at = None
    row.is_active = True
    await log_action(
        db, action="restore", module="recycle", target=str(item_id),
        detail={"kind": kind, "name": getattr(row, "student_no", "") or getattr(row, "username", "")},
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    return {"success": True, "kind": kind}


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
