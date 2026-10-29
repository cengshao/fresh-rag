"""轻量后台任务进程。

四类周期性任务，各自独立捕获异常，单任务失败不影响其它任务：
1. 文档索引兜底重试（上传时 BackgroundTasks 失败或进程重启后丢失的任务）
2. 床位锁回收（锁定 15 分钟未确认自动释放）
3. 现场指标刷新（写入 metrics_daily，供大屏与报表读取）
4. 未报到提醒（报到窗口内生成待办消息，见 services/notify.py）
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, text

from app.core.logging import get_logger
from app.db.init_db import init_db
from app.db.session import session_scope
from app.models import School
from app.rag.indexer import index_pending

logger = get_logger(__name__)

INDEX_INTERVAL = 120
LOCK_INTERVAL = 60
METRICS_INTERVAL = 300
REMIND_INTERVAL = 1800


async def _index_loop() -> None:
    while True:
        try:
            for item in await index_pending(limit=5):
                logger.info("重试索引进度 %s", item)
        except Exception:
            logger.exception("索引重试任务异常")
        await asyncio.sleep(INDEX_INTERVAL)


async def _lock_loop() -> None:
    from app.services.dorm import release_expired

    while True:
        try:
            async with session_scope() as db:
                freed = await release_expired(db)
                await db.commit()
            if freed:
                logger.info("回收超时床位锁 %s 个", freed)
        except Exception:
            logger.exception("床位锁回收异常")
        await asyncio.sleep(LOCK_INTERVAL)


async def _metrics_loop() -> None:
    from app.services.checkin import refresh_metrics

    while True:
        try:
            async with session_scope() as db:
                schools = (await db.execute(select(School.id))).scalars().all()
                for school_id in schools:
                    await refresh_metrics(db, school_id)
                await db.commit()
        except Exception:
            logger.exception("指标刷新异常")
        await asyncio.sleep(METRICS_INTERVAL)


REMIND_LOCK_KEY = 510_731


async def _try_advisory_lock(db, key: int) -> bool:
    """跨进程互斥：多 worker 同时跑会重复推送。

    SQLite（本地开发）是单进程，直接放行；PostgreSQL 用会话级 advisory lock，
    抢不到就跳过本轮，下一轮再来。
    """
    if db.bind is None or db.bind.dialect.name != "postgresql":
        return True
    try:
        return bool((await db.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": key})).scalar())
    except Exception:  # noqa: BLE001 - 加锁失败不应让任务整体崩溃
        logger.warning("advisory lock 获取失败，跳过本轮")
        return False


async def _unlock(db, key: int) -> None:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        try:
            await db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
        except Exception:  # noqa: BLE001
            pass


async def _remind_loop() -> None:
    """报到窗口开启后，给仍未开始办理的新生推送一次站内提醒（每人每天最多一条）。"""
    from app.services.message import push_reminder

    while True:
        try:
            async with session_scope() as db:
                if not await _try_advisory_lock(db, REMIND_LOCK_KEY):
                    await asyncio.sleep(REMIND_INTERVAL)
                    continue
                now = datetime.now(UTC)
                schools = (
                    await db.execute(
                        select(School).where(School.report_start.is_not(None))
                    )
                ).scalars().all()
                for school in schools:
                    start = datetime.combine(
                        school.report_start, datetime.min.time(), tzinfo=UTC
                    )
                    # 上下界都要判：报到结束一周后继续推送只会制造骚扰
                    end = (
                        datetime.combine(school.report_end, datetime.min.time(), tzinfo=UTC)
                        + timedelta(days=7)
                        if school.report_end
                        else start + timedelta(days=30)
                    )
                    if start - timedelta(days=3) <= now <= end:
                        await push_reminder(db, school.id)
                await db.commit()
                await _unlock(db, REMIND_LOCK_KEY)
        except Exception:
            logger.exception("待办提醒异常")
        await asyncio.sleep(REMIND_INTERVAL)


async def _audit_cleanup_loop() -> None:
    """每周清理超过保留期的审计日志，避免表无限增长。"""
    from app.core.config import settings
    from app.models import AuditLog

    while True:
        try:
            cutoff = datetime.now(UTC) - timedelta(days=settings.AUDIT_RETENTION_DAYS)
            async with session_scope() as db:
                result = await db.execute(
                    delete(AuditLog).where(AuditLog.created_at < cutoff)
                )
                logger.info("审计日志清理完成 removed=%s", result.rowcount)
        except Exception:
            logger.exception("审计日志清理异常")
        await asyncio.sleep(7 * 24 * 3600)


async def _audit_replay_loop() -> None:
    """审计降级文件回放：数据库恢复后自动补写，避免审计缺口。"""
    from app.services.audit import replay_failed_audits

    while True:
        try:
            async with session_scope() as db:
                replayed = await replay_failed_audits(db)
            if replayed:
                logger.info("审计降级记录已回放 %s 条", replayed)
        except Exception:
            logger.exception("审计降级记录回放失败")
        await asyncio.sleep(60)


async def main() -> None:
    await init_db()
    logger.info("worker 启动：索引 %ss / 床位锁 %ss / 指标 %ss / 提醒 %ss",
                INDEX_INTERVAL, LOCK_INTERVAL, METRICS_INTERVAL, REMIND_INTERVAL)
    await asyncio.gather(
        _index_loop(), _lock_loop(), _metrics_loop(), _remind_loop(),
        _audit_cleanup_loop(), _audit_replay_loop(), return_exceptions=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
