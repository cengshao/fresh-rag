"""学校清理命令：保留指定学校，其余物理删除。

测试刻意只删自己造的临时学校，避免影响同一会话里其他用例依赖的
启明大学（QMU）与临江理工大学（LJUT）。
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.cli import _purge_schools
from app.db.session import session_scope
from app.models import School

pytestmark = pytest.mark.asyncio

TEMP_CODE = "TMPDEL"


async def _all_codes() -> set[str]:
    async with session_scope() as db:
        rows = (await db.execute(select(School.code))).scalars().all()
    return set(rows)


async def _create_temp_school() -> None:
    async with session_scope() as db:
        exists = (
            await db.execute(select(School).where(School.code == TEMP_CODE))
        ).scalar_one_or_none()
        if exists is not None:
            return
        db.add(
            School(
                id=uuid.uuid4(),
                name="待删测试大学",
                code=TEMP_CODE,
                short_name="待删",
                status="active",
                theme_color="#1E5EFF",
            )
        )


async def _keep_codes_except(code: str) -> str:
    codes = await _all_codes()
    return ",".join(sorted(item for item in codes if item != code))


async def test_unknown_keep_code_rejected(prepared_db):
    before = await _all_codes()
    rc = await _purge_schools("NO_SUCH_CODE", yes=False, purge_files=False, no_backup=True)
    assert rc == 2
    assert await _all_codes() == before


async def test_dry_run_deletes_nothing(prepared_db):
    await _create_temp_school()
    before = await _all_codes()
    keep = await _keep_codes_except(TEMP_CODE)

    rc = await _purge_schools(keep, yes=False, purge_files=False, no_backup=True)

    assert rc == 0
    assert await _all_codes() == before
    assert TEMP_CODE in (await _all_codes())


async def test_purge_removes_only_unlisted_school(prepared_db):
    await _create_temp_school()
    keep = await _keep_codes_except(TEMP_CODE)
    others = await _all_codes() - {TEMP_CODE}

    rc = await _purge_schools(keep, yes=True, purge_files=False, no_backup=True)

    assert rc == 0
    after = await _all_codes()
    assert TEMP_CODE not in after
    assert after == others


async def test_purge_is_idempotent(prepared_db):
    """再次执行时目标已不存在，只应提示没有需要删除的学校。"""
    codes = await _all_codes()
    keep = ",".join(sorted(codes))
    rc = await _purge_schools(keep, yes=True, purge_files=False, no_backup=True)
    assert rc == 0
    assert await _all_codes() == codes
