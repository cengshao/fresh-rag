"""一次性补齐历史学生缺失的报到进度行。

用途：GET 改为只读后，历史库中可能仍有学生没有 `student_flow_progress` 行。
在发布前执行一次即可；不要放进请求路径或每次启动执行。

用法：
    cd backend
    python scripts/backfill_progress.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.db.init_db import init_db
from app.db.session import session_scope
from app.models import Student
from app.services.flow_service import ensure_progress_rows


async def main() -> int:
    await init_db()
    total = 0
    async with session_scope() as db:
        students = (
            await db.execute(select(Student).where(Student.deleted_at.is_(None)))
        ).scalars().all()
        for student in students:
            await ensure_progress_rows(db, student)
            total += 1
            if total % 200 == 0:
                await db.flush()
                print(f"已处理 {total} 名学生")
    print(f"完成：检查 {total} 名学生，缺失进度行已补齐")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
