"""管理端—账号、角色与权限。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_perms
from app.core.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionError_,
    ValidationError,
)
from app.core.pagination import Page, PageParams
from app.core.security import hash_password, password_strength_error
from app.core.tenant import TenantContext, get_platform_admin, get_tenant
from app.db.session import get_db
from app.models import Permission, Role, User
from app.schemas.common import Message
from app.schemas.user import (
    ResetPasswordRequest,
    RoleCreate,
    RoleOut,
    RoleUpdate,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services.audit import log_action

router = APIRouter(prefix="/users", tags=["管理端-账号权限"])


def _user_out(user: User) -> UserOut:
    data = UserOut.model_validate(user)
    data.role_name = user.role.name if user.role else ""
    return data


async def _load_user(db: AsyncSession, tenant: TenantContext, user_id: uuid.UUID) -> User:
    stmt = select(User).where(User.id == user_id, User.deleted_at.is_(None))
    if tenant.school_id is not None:
        stmt = stmt.where(User.school_id == tenant.school_id)
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None:
        raise NotFoundError("账号不存在")
    return user


async def _load_role(db: AsyncSession, role_id: uuid.UUID | None) -> Role | None:
    if role_id is None:
        return None
    role = (await db.execute(select(Role).where(Role.id == role_id))).scalar_one_or_none()
    if role is None:
        raise NotFoundError("角色不存在")
    return role


def _assert_role_assignable(operator: User, role: Role | None) -> None:
    """禁止越级授权：非平台超管不能分配平台超管角色，也不能授予自己没有的权限。"""
    if role is None or operator.is_platform_admin:
        return
    if role.code == "super_admin":
        raise PermissionError_("不能分配平台超级管理员角色")
    granted = operator.permission_codes
    if "*" in granted:
        return
    extra = {p.code for p in role.permissions} - granted
    if extra:
        raise PermissionError_(
            "不能授予自己不具备的权限：" + "、".join(sorted(extra))
        )


@router.get("", response_model=Page[UserOut], summary="管理员列表")
async def list_users(
    q: str | None = Query(None),
    role_id: uuid.UUID | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    _: User = Depends(require_perms("system:read")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(User).where(User.deleted_at.is_(None))
    if tenant.school_id is not None:
        stmt = stmt.where(User.school_id == tenant.school_id)
    if role_id:
        stmt = stmt.where(User.role_id == role_id)
    if q:
        stmt = stmt.where(
            or_(User.username.ilike(f"%{q}%"), User.name.ilike(f"%{q}%"), User.phone.ilike(f"%{q}%"))
        )
    total = int((await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one())
    rows = (
        await db.execute(
            stmt.order_by(User.created_at.desc()).offset((page - 1) * size).limit(size)
        )
    ).scalars().all()
    return Page.build([_user_out(u) for u in rows], total, PageParams(page=page, size=size))


@router.post("", response_model=UserOut, status_code=201, summary="新增管理员")
async def create_user(
    payload: UserCreate,
    request: Request,
    operator: User = Depends(require_perms("system:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    err = password_strength_error(payload.password)
    if err:
        raise ValidationError(err)
    exists = (
        await db.execute(select(User).where(User.username == payload.username))
    ).scalar_one_or_none()
    if exists:
        raise ConflictError("用户名已存在")
    data = payload.model_dump(exclude={"password"})
    data["school_id"] = tenant.school_id
    data["is_superuser"] = False
    _assert_role_assignable(operator, await _load_role(db, payload.role_id))
    user = User(**data, password_hash=hash_password(payload.password))
    db.add(user)
    await log_action(
        db, action="create", module="system", target=user.username, user=operator,
        request=request, school_id=tenant.school_id,
    )
    await db.commit()
    await db.refresh(user)
    return _user_out(user)


@router.put("/{user_id}", response_model=UserOut, summary="更新管理员")
async def update_user(
    user_id: uuid.UUID,
    payload: UserUpdate,
    request: Request,
    operator: User = Depends(require_perms("system:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    user = await _load_user(db, tenant, user_id)
    if user.is_superuser and payload.is_active is False:
        raise ValidationError("不能停用超级管理员")
    updates = payload.model_dump(exclude_unset=True)
    if "role_id" in updates:
        _assert_role_assignable(operator, await _load_role(db, updates["role_id"]))
    for k, v in updates.items():
        setattr(user, k, v)
    await log_action(db, action="update", module="system", target=user.username, user=operator, request=request)
    await db.commit()
    await db.refresh(user)
    return _user_out(user)


@router.delete("/{user_id}", response_model=Message, summary="删除管理员")
async def delete_user(
    user_id: uuid.UUID,
    request: Request,
    operator: User = Depends(require_perms("system:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    user = await _load_user(db, tenant, user_id)
    if user.is_superuser:
        raise ValidationError("不能删除超级管理员")
    if user.id == operator.id:
        raise ValidationError("不能删除当前登录账号")
    from datetime import UTC, datetime

    user.deleted_at = datetime.now(UTC)
    user.is_active = False
    await log_action(
        db, action="soft_delete", module="system",
        target=user.username, user=operator, request=request,
    )
    await db.commit()
    return Message(message="账号已删除")


@router.post("/{user_id}/reset-password", response_model=Message, summary="重置密码")
async def reset_password(
    user_id: uuid.UUID,
    payload: ResetPasswordRequest,
    request: Request,
    operator: User = Depends(require_perms("system:write")),
    tenant: TenantContext = Depends(get_tenant),
    db: AsyncSession = Depends(get_db),
):
    tenant.ensure_writable()
    err = password_strength_error(payload.new_password)
    if err:
        raise ValidationError(err)
    user = await _load_user(db, tenant, user_id)
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = True
    user.failed_attempts = 0
    user.locked_until = None
    await log_action(db, action="reset_password", module="system", target=user.username, user=operator, request=request)
    await db.commit()
    return Message(message="密码已重置，首次登录需修改")


@router.get("/roles/list", response_model=list[RoleOut], summary="角色列表")
async def list_roles(
    user: User = Depends(require_perms("system:read")), db: AsyncSession = Depends(get_db)
):
    stmt = select(Role)
    # 校级角色只对同校可见；平台超管（不隶属任何学校）仍可看到全部
    if not user.is_platform_admin:
        stmt = stmt.where(
            or_(Role.school_id.is_(None), Role.school_id == user.school_id)
        )
    roles = (await db.execute(stmt.order_by(Role.created_at))).scalars().all()
    counts: dict[uuid.UUID | None, int] = {}
    for role_id, count in (
        await db.execute(select(User.role_id, func.count()).group_by(User.role_id))
    ).all():
        counts[role_id] = int(count)
    return [
        RoleOut.model_validate(
            {
                **{c: getattr(r, c) for c in ("id", "code", "name", "description", "is_builtin", "created_at", "updated_at")},
                "permissions": [{"code": p.code, "name": p.name, "module": p.module} for p in r.permissions],
                "user_count": int(counts.get(r.id, 0) or 0),
            }
        )
        for r in roles
    ]


@router.post("/roles/list", response_model=RoleOut, status_code=201, summary="新增角色")
async def create_role(
    payload: RoleCreate,
    request: Request,
    operator: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    # 这里只建平台内置角色（school_id 为空），唯一性也只在全局范围内判断
    exists = (
        await db.execute(
            select(Role).where(Role.code == payload.code, Role.school_id.is_(None))
        )
    ).scalar_one_or_none()
    if exists:
        raise ConflictError("角色编码已存在")
    perms = (
        await db.execute(select(Permission).where(Permission.code.in_(payload.permissions)))
    ).scalars().all()
    role = Role(
        code=payload.code, name=payload.name, description=payload.description,
        permissions=list(perms), school_id=None,
    )
    db.add(role)
    await log_action(db, action="create", module="system", target=f"role:{role.code}", user=operator, request=request)
    await db.commit()
    await db.refresh(role)
    return RoleOut.model_validate(
        {
            **{c: getattr(role, c) for c in ("id", "code", "name", "description", "is_builtin", "created_at", "updated_at")},
            "permissions": [{"code": p.code, "name": p.name, "module": p.module} for p in role.permissions],
            "user_count": 0,
        }
    )


@router.put("/roles/{role_id}", response_model=RoleOut, summary="更新角色权限")
async def update_role(
    role_id: uuid.UUID,
    payload: RoleUpdate,
    request: Request,
    operator: User = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    role = (await db.execute(select(Role).where(Role.id == role_id))).scalar_one_or_none()
    if role is None:
        raise NotFoundError("角色不存在")
    # 内置 super_admin 是权限体系的锚点，任何在线修改都可能把平台锁死
    if role.code == "super_admin":
        raise ValidationError("平台超级管理员角色的权限不允许在线修改")
    data = payload.model_dump(exclude_unset=True, exclude={"permissions"})
    for k, v in data.items():
        setattr(role, k, v)
    if payload.permissions is not None:
        perms = (
            await db.execute(select(Permission).where(Permission.code.in_(payload.permissions)))
        ).scalars().all()
        role.permissions = list(perms)
    await log_action(db, action="update", module="system", target=f"role:{role.code}", user=operator, request=request)
    await db.commit()
    await db.refresh(role)
    return RoleOut.model_validate(
        {
            **{c: getattr(role, c) for c in ("id", "code", "name", "description", "is_builtin", "created_at", "updated_at")},
            "permissions": [{"code": p.code, "name": p.name, "module": p.module} for p in role.permissions],
            "user_count": 0,
        }
    )
