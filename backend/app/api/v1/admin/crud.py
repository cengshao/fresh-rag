"""通用配置类 CRUD 路由工厂。

配置对象（院系、专业、宿舍、报到点、地图点位、路线、公告、FAQ）结构高度相似，
统一由本工厂生成增删改查，避免八套重复代码与不一致的分页/审计行为。

**多租户**：工厂默认按 ``school_id`` 强制隔离——列表、详情、更新、删除都先过租户过滤，
新建时由服务端注入 ``school_id``（忽略前端传值）。没有 ``school_id`` 的子表（如专业挂在院系下）
通过 ``tenant_parent`` 指定的父级做归属子查询，避免逐表写重复逻辑。

注意：本模块不能启用 `from __future__ import annotations`。
FastAPI 需要在函数定义时拿到真实的 Pydantic 类对象；延迟注解会把参数类型变成字符串，
运行时无法在模块全局作用域解析工厂参数 create_schema / update_schema，接口会退化为
"payload Field required"。其他模块可正常使用延迟注解。
"""

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_perms
from app.core.exceptions import NotFoundError, ValidationError
from app.core.pagination import Page, PageParams, paginate
from app.core.tenant import TenantContext, get_tenant
from app.db.session import get_db
from app.models import User
from app.services.audit import log_action

SerializeHook = Callable[[Any, Any], None]
# 更新前后钩子：拿到 ORM 对象与本次提交的字段，用于快照、联动重算等场景
UpdateHook = Callable[[AsyncSession, Any, dict[str, Any]], Awaitable[None]]
# 提交后钩子：只拿到 school_id，用于「写库已经生效，去重建派生数据」这类副作用
AfterCommitHook = Callable[[uuid.UUID | None], Awaitable[None]]


def build_crud_router(
    *,
    model: Any,
    out_schema: type[BaseModel],
    create_schema: type[BaseModel],
    update_schema: type[BaseModel],
    prefix: str,
    tag: str,
    module: str,
    perm_read: str,
    perm_write: str,
    search_fields: tuple[str, ...] = ("name",),
    parent_field: str | None = None,
    parent_param: str = "parent_id",
    campus_scoped: bool = True,
    has_active: bool = True,
    has_category: bool = False,
    has_status: bool = False,
    order_by: tuple[str, str] = ("sort_order", "asc"),
    serialize: SerializeHook | None = None,
    before_save: Callable[[AsyncSession, dict[str, Any]], Awaitable[None]] | None = None,
    before_update: UpdateHook | None = None,
    after_update: UpdateHook | None = None,
    after_commit: AfterCommitHook | None = None,
    tenant_school_field: str | None = "school_id",
    tenant_parent: tuple[str, Any] | None = None,
    recycle: bool = False,
) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])
    reader = require_perms(perm_read)
    writer = require_perms(perm_write)

    def _tenant_clause(tenant: TenantContext):
        """返回租户过滤表达式；平台级上下文（无 school_id）时不过滤。"""
        if tenant.school_id is None:
            return None
        if tenant_school_field:
            return getattr(model, tenant_school_field) == tenant.school_id
        if tenant_parent:
            fk_field, parent_model = tenant_parent
            sub = select(parent_model.id).where(parent_model.school_id == tenant.school_id)
            return getattr(model, fk_field).in_(sub)
        return None

    def _apply_filters(stmt: Select, tenant: TenantContext, **kw) -> Select:
        clause = _tenant_clause(tenant)
        if clause is not None:
            stmt = stmt.where(clause)
        if campus_scoped and kw.get("campus_id"):
            stmt = stmt.where(model.campus_id == kw["campus_id"])
        if parent_field and kw.get("parent_id"):
            stmt = stmt.where(getattr(model, parent_field) == kw["parent_id"])
        if has_active and kw.get("is_active") is not None:
            stmt = stmt.where(model.is_active == kw["is_active"])
        if has_category and kw.get("category"):
            stmt = stmt.where(model.category == kw["category"])
        if has_status and kw.get("status"):
            stmt = stmt.where(model.status == kw["status"])
        q = kw.get("q")
        if q and search_fields:
            cond = [getattr(model, f).ilike(f"%{q}%") for f in search_fields]
            stmt = stmt.where(or_(*cond))
        return stmt

    def _scoped(tenant: TenantContext) -> Select:
        stmt = select(model)
        clause = _tenant_clause(tenant)
        if clause is not None:
            stmt = stmt.where(clause)
        return stmt

    async def _validate_parent(db: AsyncSession, tenant: TenantContext, data: dict) -> None:
        """子表写入时校验父级归属当前学校。"""
        if not tenant_parent or tenant.school_id is None:
            return
        fk_field, parent_model = tenant_parent
        parent_id = data.get(fk_field)
        if parent_id is None:
            return
        exists = (
            await db.execute(
                select(parent_model.id).where(
                    parent_model.id == parent_id,
                    parent_model.school_id == tenant.school_id,
                )
            )
        ).scalar_one_or_none()
        if exists is None:
            raise ValidationError("所属上级不属于当前学校")

    def _out(obj: Any) -> Any:
        data = out_schema.model_validate(obj)
        if serialize:
            serialize(obj, data)
        return data

    @router.get("", response_model=Page[out_schema], summary=f"分页查询{tag}")  # type: ignore[valid-type]
    async def list_items(
        q: str | None = Query(None, description="关键字"),
        campus_id: uuid.UUID | None = Query(None),
        parent_id: uuid.UUID | None = Query(None),
        is_active: bool | None = Query(None),
        category: str | None = Query(None),
        status: str | None = Query(None),
        page: int = Query(1, ge=1),
        size: int = Query(20, ge=1, le=100),
        _: User = Depends(reader),
        tenant: TenantContext = Depends(get_tenant),
        db: AsyncSession = Depends(get_db),
    ):
        campus_id = tenant.require_campus(campus_id) if campus_scoped else campus_id
        stmt = _apply_filters(
            select(model),
            tenant,
            q=q, campus_id=campus_id, parent_id=parent_id,
            is_active=is_active, category=category, status=status,
        )
        column = getattr(model, order_by[0])
        stmt = stmt.order_by(column.asc() if order_by[1] == "asc" else column.desc())
        rows, total = await paginate(db, stmt, PageParams(page=page, size=size))
        return Page.build([_out(r) for r in rows], total, PageParams(page=page, size=size))

    @router.get("/all", response_model=list[out_schema], summary=f"查询全部{tag}（下拉用）")  # type: ignore[valid-type]
    async def list_all(
        campus_id: uuid.UUID | None = Query(None),
        parent_id: uuid.UUID | None = Query(None),
        _: User = Depends(reader),
        tenant: TenantContext = Depends(get_tenant),
        db: AsyncSession = Depends(get_db),
    ):
        campus_id = tenant.require_campus(campus_id) if campus_scoped else campus_id
        stmt = _apply_filters(
            select(model),
            tenant,
            campus_id=campus_id,
            parent_id=parent_id,
            is_active=True if has_active else None,
        )
        stmt = stmt.order_by(getattr(model, order_by[0]).asc())
        rows = (await db.execute(stmt.limit(500))).scalars().all()
        return [_out(r) for r in rows]

    @router.get("/{item_id}", response_model=out_schema, summary=f"获取{tag}详情")
    async def get_item(
        item_id: uuid.UUID,
        _: User = Depends(reader),
        tenant: TenantContext = Depends(get_tenant),
        db: AsyncSession = Depends(get_db),
    ):
        obj = (
            await db.execute(_scoped(tenant).where(model.id == item_id))
        ).scalar_one_or_none()
        if obj is None:
            raise NotFoundError(f"{tag}不存在")
        return _out(obj)

    @router.post("", response_model=out_schema, status_code=201, summary=f"新建{tag}")
    async def create_item(
        payload: create_schema,  # type: ignore[valid-type]
        request: Request,
        user: User = Depends(writer),
        tenant: TenantContext = Depends(get_tenant),
        db: AsyncSession = Depends(get_db),
    ):
        tenant.ensure_writable()
        data = payload.model_dump(exclude_unset=True)  # type: ignore[attr-defined]
        if campus_scoped and data.get("campus_id") is not None:
            tenant.require_campus(data["campus_id"])
        if tenant_school_field and tenant.school_id is not None:
            data[tenant_school_field] = tenant.school_id
        await _validate_parent(db, tenant, data)
        if before_save:
            await before_save(db, data)
        obj = model(**data)
        db.add(obj)
        await db.flush()
        await log_action(
            db, action="create", module=module, target=str(obj.id),
            detail={"name": data.get("name") or data.get("title") or data.get("question", "")},
            user=user, request=request, school_id=tenant.school_id,
        )
        await db.commit()
        if after_commit:
            await after_commit(tenant.school_id)
        await db.refresh(obj)
        return _out(obj)

    @router.put("/{item_id}", response_model=out_schema, summary=f"更新{tag}")
    async def update_item(
        item_id: uuid.UUID,
        payload: update_schema,  # type: ignore[valid-type]
        request: Request,
        user: User = Depends(writer),
        tenant: TenantContext = Depends(get_tenant),
        db: AsyncSession = Depends(get_db),
    ):
        tenant.ensure_writable()
        obj = (
            await db.execute(_scoped(tenant).where(model.id == item_id))
        ).scalar_one_or_none()
        if obj is None:
            raise NotFoundError(f"{tag}不存在")
        data = payload.model_dump(exclude_unset=True)  # type: ignore[attr-defined]
        if campus_scoped and data.get("campus_id") is not None:
            tenant.require_campus(data["campus_id"])
        # 租户字段不可被改写
        if tenant_school_field:
            data.pop(tenant_school_field, None)
        await _validate_parent(db, tenant, data)
        if before_save:
            await before_save(db, data)
        if before_update:
            await before_update(db, obj, data)
        for k, v in data.items():
            setattr(obj, k, v)
        if after_update:
            await after_update(db, obj, data)
        await log_action(
            db, action="update", module=module, target=str(item_id),
            detail={"fields": list(data.keys())}, user=user, request=request,
            school_id=tenant.school_id,
        )
        await db.commit()
        if after_commit:
            await after_commit(tenant.school_id)
        await db.refresh(obj)
        return _out(obj)

    @router.delete("/{item_id}", summary=f"删除{tag}")
    async def delete_item(
        item_id: uuid.UUID,
        request: Request,
        user: User = Depends(writer),
        tenant: TenantContext = Depends(get_tenant),
        db: AsyncSession = Depends(get_db),
    ):
        tenant.ensure_writable()
        obj = (
            await db.execute(_scoped(tenant).where(model.id == item_id))
        ).scalar_one_or_none()
        if obj is None:
            raise NotFoundError(f"{tag}不存在")

        recycle_id = ""
        if recycle:
            # 先存快照再删：恢复时按原 ID 写回，不影响其他关联
            from app.services.recycle import snapshot_for_delete

            entry = await snapshot_for_delete(
                db, obj, deleted_by=user.name or user.username
            )
            recycle_id = str(entry.id)
        await db.delete(obj)
        await log_action(
            db, action="delete", module=module, target=str(item_id),
            detail={"recycle_id": recycle_id} if recycle_id else None,
            user=user, request=request, school_id=tenant.school_id,
        )
        await db.commit()
        if after_commit:
            await after_commit(tenant.school_id)
        return {
            "success": True,
            "message": "已移入回收站" if recycle_id else "已删除",
            "recycle_id": recycle_id,
        }

    return router
