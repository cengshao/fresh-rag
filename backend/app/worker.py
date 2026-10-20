"""轻量后台任务进程：兜底重试未完成的文档索引。

文档上传时由 FastAPI BackgroundTasks 触发索引；若进程重启导致任务丢失，
本进程会周期性扫描 pending/failed 状态文档并重试，保证最终一致。
"""

from __future__ import annotations

import asyncio

from app.core.logging import get_logger
from app.db.init_db import init_db
from app.rag.indexer import index_pending

logger = get_logger(__name__)

INTERVAL_SECONDS = 120


async def main() -> None:
    await init_db()
    logger.info("worker 启动，扫描间隔 %s 秒", INTERVAL_SECONDS)
    while True:
        try:
            results = await index_pending(limit=5)
            for item in results:
                logger.info("重试索引进度 %s", item)
        except Exception:
            logger.exception("索引重试任务异常")
        await asyncio.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    asyncio.run(main())
