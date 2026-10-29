"""审计日志写入（失败不阻断业务）。"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.netutil import resolve_client_ip
from app.models import AuditLog, School, Student, User

logger = get_logger(__name__)

# 学校名缓存：审计写入频繁，避免每次写日志都查一次学校表
_SCHOOL_NAME_CACHE: dict[uuid.UUID, str] = {}


async def _school_name(db: AsyncSession, school_id: uuid.UUID) -> str:
    cached = _SCHOOL_NAME_CACHE.get(school_id)
    if cached:
        return cached
    from sqlalchemy import select

    name = (
        await db.execute(select(School.name).where(School.id == school_id))
    ).scalar_one_or_none()
    if name:
        _SCHOOL_NAME_CACHE[school_id] = name
        return name
    return ""


def client_ip(request: Request | None) -> str:
    if request is None:
        return ""
    return resolve_client_ip(request)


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
    school_id: uuid.UUID | None = None,
    school_name: str = "",
) -> None:
    try:
        actor_id = user.id if user else (student.id if student else None)
        actor_name = (
            user.username if user else (student.student_no if student else "anonymous")
        )
        actor_type = "admin" if user else ("student" if student else "system")
        # 未显式传入时从操作者本身推导租户，避免遗漏
        if school_id is None:
            school_id = user.school_id if user else (student.school_id if student else None)
        if school_id is not None and not school_name:
            school_name = await _school_name(db, school_id)
        db.add(
            AuditLog(
                school_id=school_id,
                school_name=school_name[:120],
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
    except Exception as exc:  # 审计不能影响主流程，但必须留痕并告警
        from app.core.alerts import schedule_alert
        from app.core.config import settings

        logger.warning("审计日志写入失败: %s", exc)
        try:
            import json
            from datetime import UTC, datetime
            from pathlib import Path

            fallback = Path(settings.LOG_DIR) / "audit-failed.jsonl"
            fallback.parent.mkdir(parents=True, exist_ok=True)
            with fallback.open("a", encoding="utf-8") as fh:
                fh.write(
                    json.dumps(
                        {
                            "ts": datetime.now(UTC).isoformat(timespec="seconds"),
                            "action": action,
                            "module": module,
                            "target": target,
                            "school_id": str(school_id or ""),
                            "detail": detail or {},
                            "error": str(exc)[:300],
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        except OSError:
            logger.exception("审计失败记录落盘也失败")
        schedule_alert("审计日志写入失败", f"{action}/{module}: {exc}"[:500], key="audit_write")
