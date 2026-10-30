"""管理端认证接口。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import get_current_user
from app.core.exceptions import AuthError, RateLimitError
from app.core.limiter import allow
from app.core.security import (
    create_token,
    decode_token,
    hash_password,
    password_strength_error,
    password_version,
    token_ttl_seconds,
    verify_password,
)
from app.core.token_store import is_revoked, revoke
from app.db.session import get_db
from app.models import User
from app.schemas.auth import (
    AdminLoginRequest,
    ChangePasswordRequest,
    LogoutRequest,
    MeResponse,
    RefreshRequest,
    TokenResponse,
)
from app.schemas.common import Message
from app.services.audit import client_ip, log_action
from app.services.auth_service import (
    admin_tokens,
    authenticate_admin,
    revoke_refresh_token,
    school_brief,
)

router = APIRouter(prefix="/auth", tags=["管理端-认证"])
REFRESH_COOKIE = "fresh_refresh"


def _cookie_mode() -> bool:
    return settings.AUTH_COOKIE_MODE.strip().lower() == "cookie"


def _attach_refresh_cookie(response: Response, token: str) -> None:
    if not _cookie_mode():
        return
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        httponly=True,
        secure=settings.ENV == "prod",
        samesite="strict",
        path=f"{settings.API_V1_PREFIX}/admin/auth",
    )


@router.post("/login", response_model=TokenResponse, summary="管理员登录")
async def login(
    payload: AdminLoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    account_key = f"{payload.username.strip().lower()}:{client_ip(request)}"
    if settings.RATE_LIMIT_ENABLED and not await allow(
        f"login:{account_key}", settings.LOGIN_RATE_LIMIT_PER_MINUTE
    ):
        raise RateLimitError("登录尝试过于频繁，请稍后再试")
    user = await authenticate_admin(db, payload.username, payload.password)
    user.last_login_ip = client_ip(request)
    school = await school_brief(db, user.school_id)
    await log_action(
        db, action="login", module="auth", target=user.username, user=user, request=request,
        school_id=user.school_id, school_name=school.name if school else "",
    )
    await db.commit()
    data = TokenResponse(**admin_tokens(user, school))
    if _cookie_mode() and data.refresh_token:
        _attach_refresh_cookie(response, data.refresh_token)
        data.refresh_token = None
    return data


@router.post("/refresh", response_model=TokenResponse, summary="刷新访问令牌")
async def refresh(
    payload: RefreshRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    raw_token = payload.refresh_token or request.cookies.get(REFRESH_COOKIE, "")
    data = decode_token(raw_token, expect="refresh")
    if not data or data.get("scope") != "admin":
        raise AuthError("刷新令牌无效，请重新登录")
    user = (
        await db.execute(select(User).where(User.id == uuid.UUID(str(data["sub"]))))
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        raise AuthError("账号不存在或已停用")
    # 改密后旧刷新令牌必须失效，否则「改密踢下线」可被绕过
    if data.get("pv") != password_version(user.password_hash):
        raise AuthError("密码已变更，请重新登录")
    if await is_revoked(data.get("jti")):
        raise AuthError("刷新令牌已失效，请重新登录")
    # 轮换：旧 jti 立即作废，重放同一刷新令牌会被拒绝
    await revoke(data.get("jti"), token_ttl_seconds(data))
    school = await school_brief(db, user.school_id)
    tokens = TokenResponse(**admin_tokens(user, school))
    if _cookie_mode() and tokens.refresh_token:
        _attach_refresh_cookie(response, tokens.refresh_token)
        tokens.refresh_token = None
    return tokens


@router.get("/me", response_model=MeResponse, summary="当前登录管理员信息")
async def me(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> MeResponse:
    data = MeResponse.model_validate(user)
    data.permissions = sorted(user.permission_codes)
    data.is_platform_admin = user.is_platform_admin
    school = await school_brief(db, user.school_id)
    data.school_name = school.name if school else ""
    return data


@router.post("/change-password", response_model=Message, summary="修改密码")
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Message:
    if not verify_password(payload.old_password, user.password_hash):
        raise AuthError("原密码不正确")
    err = password_strength_error(payload.new_password)
    if err:
        raise AuthError(err)
    if payload.old_password == payload.new_password:
        raise AuthError("新密码不能与原密码相同")
    db_user = (await db.execute(select(User).where(User.id == user.id))).scalar_one()
    db_user.password_hash = hash_password(payload.new_password)
    db_user.must_change_password = False
    await log_action(db, action="change_password", module="auth", user=user, request=request)
    await db.commit()
    return Message(message="密码修改成功")


@router.post("/logout", response_model=Message, summary="退出登录")
async def logout(
    request: Request,
    response: Response,
    payload: LogoutRequest | None = Body(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Message:
    # 登出同时吊销 access 与 refresh：只吊销 access 时，refresh 仍可换出新令牌
    raw_refresh = (payload.refresh_token if payload else "") or request.cookies.get(
        REFRESH_COOKIE, ""
    )
    await revoke_refresh_token(
        raw_refresh,
        scope="admin",
        subject=str(user.id),
        password_hash=user.password_hash,
    )
    token_payload = getattr(request.state, "token_payload", None) or {}
    await revoke(token_payload.get("jti"), token_ttl_seconds(token_payload))
    if _cookie_mode():
        response.delete_cookie(REFRESH_COOKIE, path=f"{settings.API_V1_PREFIX}/admin/auth")
    await log_action(db, action="logout", module="auth", user=user, request=request)
    await db.commit()
    return Message(message="已退出登录")


@router.get("/permissions", summary="权限字典")
async def permission_dict(_: User = Depends(get_current_user)) -> dict:
    from app.db.seed_data import PERMISSIONS

    return {"items": [{"code": c, "name": n, "module": m} for c, n, m in PERMISSIONS]}


__all__ = ["router", "create_token"]
