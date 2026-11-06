"""worker 任务级互斥：拿不到锁跳过本轮，本轮结束必须释放。

多开 worker 时靠这把锁避免重复执行；如果释放不掉，下一轮就会永久跳过该任务。
"""

from __future__ import annotations

import pytest

from app.worker import LOCK_INDEX, LOCK_PAYMENT, _task_guard

pytestmark = pytest.mark.asyncio


async def test_guard_releases_after_round(prepared_db):
    async with _task_guard(LOCK_INDEX) as ok:
        assert ok, "首轮应能拿到锁"
    # 上一轮退出必须释放，否则任务会被永久跳过
    async with _task_guard(LOCK_INDEX) as ok_again:
        assert ok_again


async def test_different_tasks_do_not_block_each_other(prepared_db):
    async with _task_guard(LOCK_INDEX) as first:
        assert first
        async with _task_guard(LOCK_PAYMENT) as second:
            assert second, "不同任务的锁必须相互独立"


async def test_guard_releases_on_exception(prepared_db):
    with pytest.raises(RuntimeError):
        async with _task_guard(LOCK_INDEX) as ok:
            assert ok
            raise RuntimeError("任务体抛异常")

    async with _task_guard(LOCK_INDEX) as ok_again:
        assert ok_again, "异常退出也必须释放锁，否则任务再也跑不起来"
