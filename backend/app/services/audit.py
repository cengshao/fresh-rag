"""审计日志写入（失败不阻断业务）。"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models import AuditLog, Student, User

logger = get_logger(__name__)


def client_ip(request: Request | None) -> str:
    if request is None:
        return ""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else ""


async def log_action(
    db: AsyncSession,
    *,
    action: str,
    module: str,
    target: str = "",
    detail: dict[str, Any] | None = None,
    user: User | None = None,
    student: Student | None = None,
    request: Request | None = None,
    success: bool = True,
) -> None:
    try:
        actor_id = user.id if user else (student.id if student else None)
        actor_name = (
            user.username if user else (student.student_no if student else "anonymous")
        )
        actor_type = "admin" if user else ("student" if student else "system")
        db.add(
            AuditLog(
                user_id=actor_id,
                username=actor_name,
                actor_type=actor_type,
                action=action,
                module=module,
                target=target[:200],
                detail=detail or {},
                ip=client_ip(request),
                user_agent=(request.headers.get("user-agent", "")[:300] if request else ""),
                success=success,
            )
        )
    except Exception as exc:  # 审计不能影响主流程
        logger.warning("审计日志写入失败: %s", exc)
