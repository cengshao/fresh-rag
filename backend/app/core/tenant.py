"""租户上下文：把「当前请求属于哪所学校」解析成一个不可变对象。

隔离规则（越权一律 404，避免用状态码探测他校资源是否存在）：

- 平台超管（``is_superuser`` 且 ``school_id IS NULL``）：通过 ``X-School-Id`` 头
  或 ``school_id`` 查询参数指定目标学校，缺失返回 400 ``SCHOOL_REQUIRED``。
- 学校管理员：强制使用自身 ``school_id``；若请求头指向其他学校 → 404。
- 学校处于 ``suspended`` / ``archived``：本校管理员与学生一律 403；
  平台超管可只读进入（``readonly=True``），写操作由各路由自行拒绝。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import get_current_user
from app.core.exceptions import (
    NotFoundError,
    PermissionError_,
    SchoolRequiredError,
    SchoolSuspendedError,
)
from app.core.logging import get_logger
from app.db.session import get_db
from app.models import Campus, School, User

logger = get_logger(__name__)

SCHOOL_HEADER = "X-School-Id"
USABLE_STATUS = ("active", "trial")


@dataclass(frozen=True)
class TenantContext:
    """当前请求的租户视图。所有查询都应先按 ``school_id`` 过滤。"""

    school_id: uuid.UUID | None
    school: School | None
    is_platform_admin: bool
    campus_ids: frozenset[uuid.UUID] = frozenset()
    main_campus_id: uuid.UUID | None = None
    readonly: bool = False

    @property
    def school_name(self) -> str:
        return self.school.name if self.school else "平台"

    def require_campus(self, campus_id: uuid.UUID | None) -> uuid.UUID | None:
        """校验校区归属；传 None 时回落到主校区，非法值统一 404。"""
        if self.school_id is None:
            return campus_id
        if campus_id is None:
            return self.main_campus_id
        if campus_id not in self.campus_ids:
            logger.warning(
                "跨租户校区访问被拒绝 school=%s campus=%s", self.school_id, campus_id
            )
            raise NotFoundError("校区不存在")
        return campus_id

    def ensure_writable(self) -> None:
        if self.readonly:
            raise PermissionError_("该学校已停用，仅可查看")


async def _load_school_context(
    db: AsyncSession, school: School, *, is_platform_admin: bool
) -> TenantContext:
    rows = (
        await db.execute(
            select(Campus.id, Campus.is_main)
            .where(Campus.school_id == school.id)
            .order_by(Campus.sort_order)
        )
    ).all()
    campus_ids = frozenset(r[0] for r in rows)
    main = next((r[0] for r in rows if r[1]), rows[0][0] if rows else None)
    usable = school.status in USABLE_STATUS
    return TenantContext(
        school_id=school.id,
        school=school,
        is_platform_admin=is_platform_admin,
        campus_ids=campus_ids,
        main_campus_id=main,
        readonly=(not usable) and is_platform_admin,
    )


def _requested_school_id(request: Request) -> uuid.UUID | None:
    raw = request.headers.get(SCHOOL_HEADER) or request.query_params.get("school_id")
    if not raw:
        return None
    try:
        return uuid.UUID(str(raw))
    except (ValueError, TypeError):
        return None


async def get_tenant(
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> TenantContext:
    """租户依赖：管理端与学校级接口统一使用。"""
    requested = _requested_school_id(request)

    if user.is_platform_admin:
        if requested is None:
            raise SchoolRequiredError()
        school = (
            await db.execute(select(School).where(School.id == requested))
        ).scalar_one_or_none()
        if school is None:
            raise NotFoundError("学校不存在")
        return await _load_school_context(db, school, is_platform_admin=True)

    if user.school_id is None:
        raise SchoolRequiredError("账号未绑定学校，请联系平台管理员")

    if requested is not None and requested != user.school_id:
        logger.warning(
            "跨租户访问被拒绝 user=%s target=%s path=%s",
            user.username, requested, request.url.path,
        )
        raise NotFoundError("学校不存在")

    school = (
        await db.execute(select(School).where(School.id == user.school_id))
    ).scalar_one_or_none()
    if school is None:
        raise NotFoundError("学校不存在")
    if school.status not in USABLE_STATUS:
        raise SchoolSuspendedError()
    return await _load_school_context(db, school, is_platform_admin=False)


async def get_platform_admin(
    request: Request, user: User = Depends(get_current_user)
) -> User:
    """平台级接口（建校、学校列表、平台统计）专用依赖。"""
    if not user.is_platform_admin:
        raise PermissionError_("仅平台管理员可执行该操作")
    allowlist = settings.platform_admin_ip_list
    if allowlist:
        import ipaddress

        from app.core.netutil import resolve_client_ip

        client = resolve_client_ip(request)
        try:
            allowed = any(
                ipaddress.ip_address(client) in ipaddress.ip_network(item, strict=False)
                for item in allowlist
            )
        except ValueError:
            logger.error("PLATFORM_ADMIN_IP_ALLOWLIST 配置不合法，拒绝平台访问")
            allowed = False
        if not allowed:
            logger.warning("平台接口来源不在白名单 user=%s ip=%s", user.username, client)
            raise PermissionError_("当前网络不允许访问平台管理接口")
    return user


async def get_student_tenant(
    db: AsyncSession = Depends(get_db),
) -> None:  # pragma: no cover - 学生接口直接用 student.school_id
    """占位：学生端不需要租户头，学校来自 JWT 内的 student.school_id。"""
    return None
