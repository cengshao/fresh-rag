"""轻量后台任务进程。

五类周期性任务，各自独立捕获异常，单任务失败不影响其它任务：
1. 文档索引兜底重试（上传时 BackgroundTasks 失败或进程重启后丢失的任务）
2. 床位锁回收（锁定 15 分钟未确认自动释放）
3. 现场指标刷新（写入 metrics_daily，供大屏与报表读取）
4. 未报到提醒（报到窗口内生成待办消息，见 services/notify.py）
5. 支付单维护（主动查单兜底 + 超时关单）
"""

from __future__ import annotations

import asyncio
import signal
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select

from app.core.locks import try_lock, unlock
from app.core.logging import get_logger
from app.core.timeutil import day_start_utc
from app.db.init_db import init_db
from app.db.session import SessionFactory, session_scope
from app.models import School
from app.rag.indexer import index_pending

logger = get_logger(__name__)

INDEX_INTERVAL = 120
LOCK_INTERVAL = 60
METRICS_INTERVAL = 300
REMIND_INTERVAL = 1800
PAYMENT_INTERVAL = 300

# 任务级互斥 key（PG advisory lock 用固定整数，跨进程一致）
LOCK_INDEX = 0x494458
LOCK_DORM = 0x444F524D
LOCK_METRICS = 0x4D545243
LOCK_REMIND = 0x524D4E44
LOCK_PAYMENT = 0x5041594D
LOCK_AUDIT = 0x41554454


@asynccontextmanager
async def _task_guard(key: int):
    """任务级互斥：拿不到锁说明别的 worker 正在跑，本轮直接跳过。

    多开 worker 时避免重复执行；PG 的事务级 advisory lock 随连接关闭释放，
    SQLite 的进程内锁需要显式 unlock。
    """
    db = SessionFactory()
    try:
        if not await try_lock(db, key):
            yield False
            return
        try:
            yield True
        finally:
            await unlock(db, key)
    finally:
        await db.close()


async def _index_loop() -> None:
    while True:
        try:
            async with _task_guard(LOCK_INDEX) as ok:
                if ok:
                    for item in await index_pending(limit=5):
                        logger.info("重试索引进度 %s", item)
        except Exception:
            logger.exception("索引重试任务异常")
        await asyncio.sleep(INDEX_INTERVAL)


async def _lock_loop() -> None:
    from app.services.dorm import release_expired

    while True:
        try:
            async with _task_guard(LOCK_DORM) as ok:
                if ok:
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
            async with _task_guard(LOCK_METRICS) as ok:
                if ok:
                    async with session_scope() as db:
                        schools = (await db.execute(select(School.id))).scalars().all()
                        for school_id in schools:
                            await refresh_metrics(db, school_id)
                        await db.commit()
        except Exception:
            logger.exception("指标刷新异常")
        await asyncio.sleep(METRICS_INTERVAL)


async def _remind_once() -> None:
    """给报到窗口内仍未开始办理的新生推一条站内提醒（每人每天最多一条）。"""
    from app.services.message import push_reminder

    async with session_scope() as db:
        now = datetime.now(UTC)
        schools = (
            await db.execute(select(School).where(School.report_start.is_not(None)))
        ).scalars().all()
        for school in schools:
            if school.report_start is None:
                continue
            start = day_start_utc(school.report_start)
            # 上下界都要判：报到结束一周后继续推送只会制造骚扰
            end = (
                day_start_utc(school.report_end) + timedelta(days=7)
                if school.report_end
                else start + timedelta(days=30)
            )
            if start - timedelta(days=3) <= now <= end:
                await push_reminder(db, school.id)
        await db.commit()


async def _remind_loop() -> None:
    """报到提醒。

    单校级别的去重与互斥在 ``push_reminder`` 内部完成；这里再加一层任务级锁，
    是为了多开 worker 时不会有两个进程同时扫全量学校。
    """
    while True:
        try:
            async with _task_guard(LOCK_REMIND) as ok:
                if ok:
                    await _remind_once()
        except Exception:
            logger.exception("待办提醒异常")
        await asyncio.sleep(REMIND_INTERVAL)


async def _payment_loop() -> None:
    """支付单维护：先主动查单兜底，再关掉确实超时的单。

    顺序不能反——先关单会让「其实已支付但回调丢了」的单失去补救机会。
    """
    from app.services.payment import close_expired, sync_pending

    while True:
        try:
            async with _task_guard(LOCK_PAYMENT) as ok:
                if ok:
                    async with session_scope() as db:
                        await sync_pending(db)
                        await close_expired(db)
                        await db.commit()
        except Exception:
            logger.exception("支付单维护异常")
        await asyncio.sleep(PAYMENT_INTERVAL)


async def _audit_cleanup_loop() -> None:
    """每周清理超过保留期的审计日志，避免表无限增长。"""
    from app.core.config import settings
    from app.models import AuditLog

    while True:
        try:
            async with _task_guard(LOCK_AUDIT) as ok:
                if ok:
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
    logger.info("worker 启动：索引 %ss / 床位锁 %ss / 指标 %ss / 提醒 %ss / 支付 %ss",
                INDEX_INTERVAL, LOCK_INTERVAL, METRICS_INTERVAL, REMIND_INTERVAL,
                PAYMENT_INTERVAL)

    tasks = [
        asyncio.create_task(coro)
        for coro in (
            _index_loop(), _lock_loop(), _metrics_loop(), _remind_loop(),
            _payment_loop(), _audit_cleanup_loop(), _audit_replay_loop(),
        )
    ]
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            # Windows 不支持 add_signal_handler，靠 KeyboardInterrupt 退出
            pass

    stopper = asyncio.create_task(stop.wait())
    try:
        await asyncio.wait([stopper, *tasks], return_when=asyncio.FIRST_COMPLETED)
    finally:
        # 优雅停机：先取消再回收，避免半途退出留下未提交的事务
        stopper.cancel()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        logger.info("worker 已停止")


if __name__ == "__main__":
    asyncio.run(main())
