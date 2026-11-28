"""管理端—通知公告与常见问题（按学校隔离）。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.admin.crud import build_crud_router
from app.core.deps import require_perms
from app.core.exceptions import NotFoundError
from app.core.pagination import Page, PageParams
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import Faq, Notice, User
from app.schemas.notice import (
    FaqCreate,
    FaqOut,
    FaqUpdate,
    NoticeCreate,
    NoticeOut,
    NoticeUpdate,
)
from app.services.audit import log_action
from app.services.faq_index import schedule_faq_index

router = APIRouter(prefix="/notice", tags=["管理端-公告配置"])


@router.get("/notices", response_model=Page[NoticeOut], summary="公告列表")
async def list_notices(
    campus_id: uuid.UUID | None = Query(None),
    q: str | None = Query(None),
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    _: User = Depends(require_perms("notice:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    campus_id = tenant.require_campus(campus_id)
    stmt = select(Notice).where(Notice.school_id == tenant.school_id)
    if campus_id:
        stmt = stmt.where(or_(Notice.campus_id == campus_id, Notice.campus_id.is_(None)))
    if status:
        stmt = stmt.where(Notice.status == status)
    if q:
        stmt = stmt.where(or_(Notice.title.ilike(f"%{q}%"), Notice.summary.ilike(f"%{q}%")))
    total = int((await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one())
    rows = (
        await db.execute(
            stmt.order_by(Notice.is_top.desc(), Notice.created_at.desc())
            .offset((page - 1) * size).limit(size)
        )
    ).scalars().all()
    return Page.build(list(rows), total, PageParams(page=page, size=size))


@router.post("/notices", response_model=NoticeOut, status_code=201, summary="发布公告")
async def create_notice(
    payload: NoticeCreate,
    request: Request,
    user: User = Depends(require_perms("notice:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    data = payload.model_dump()
    if data.get("campus_id") is not None:
        data["campus_id"] = tenant.require_campus(data["campus_id"])
    notice = Notice(
        **data, school_id=tenant.school_id,
        author_id=user.id, author_name=user.name or user.username,
    )
    if notice.status == "published":
        notice.published_at = datetime.now(UTC)
    db.add(notice)
    await log_action(
        db, action="create", module="notice", target=notice.title,
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    await db.refresh(notice)
    return notice


async def _load_notice(db: AsyncSession, tenant: TenantContext, notice_id: uuid.UUID) -> Notice:
    notice = (
        await db.execute(
            select(Notice).where(
                Notice.id == notice_id, Notice.school_id == tenant.school_id
            )
        )
    ).scalar_one_or_none()
    if notice is None:
        raise NotFoundError("公告不存在")
    return notice


@router.put("/notices/{notice_id}", response_model=NoticeOut, summary="更新公告")
async def update_notice(
    notice_id: uuid.UUID,
    payload: NoticeUpdate,
    request: Request,
    user: User = Depends(require_perms("notice:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    notice = await _load_notice(db, tenant, notice_id)
    data = payload.model_dump(exclude_unset=True)
    if data.get("campus_id") is not None:
        data["campus_id"] = tenant.require_campus(data["campus_id"])
    for k, v in data.items():
        setattr(notice, k, v)
    if data.get("status") == "published" and notice.published_at is None:
        notice.published_at = datetime.now(UTC)
    await log_action(
        db, action="update", module="notice", target=notice.title,
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    await db.refresh(notice)
    return notice


@router.delete("/notices/{notice_id}", summary="删除公告")
async def delete_notice(
    notice_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_perms("notice:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    notice = await _load_notice(db, tenant, notice_id)
    from app.services.recycle import snapshot_for_delete

    entry = await snapshot_for_delete(
        db, notice, deleted_by=user.name or user.username
    )
    await db.delete(notice)
    await log_action(
        db, action="delete", module="notice", target=notice.title,
        detail={"recycle_id": str(entry.id)},
        user=user, request=request, school_id=tenant.school_id,
    )
    await db.commit()
    return {"success": True, "recycle_id": str(entry.id)}


async def _resync_faq_index(school_id: uuid.UUID | None) -> None:
    """FAQ 增删改后重建问答索引：交给后台任务，不让管理员等 embedding。"""
    schedule_faq_index(school_id)


router.include_router(
    build_crud_router(
        model=Faq, out_schema=FaqOut, create_schema=FaqCreate, update_schema=FaqUpdate,
        prefix="/faqs", tag="常见问题", module="notice", perm_read="notice:read",
        perm_write="notice:write", search_fields=("question", "answer", "keywords"),
        has_category=True, has_status=False, campus_scoped=True, recycle=True,
        # FAQ 是问答语料的一部分：写完立刻在后台重建索引，管理员不用记得点同步
        after_commit=_resync_faq_index,
    )
)
