"""本地时区与“自然日”边界工具。

数据库统一存 UTC；展示与业务日界（预约、报到统计、提醒）统一按
``LOCAL_TIMEZONE``（默认 Asia/Shanghai）计算，避免同一系统里混用
`date.today()`、`datetime.now(UTC).date()` 造成 8 小时偏差。
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time, timedelta, timezone, tzinfo
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.config import settings

logger = logging.getLogger(__name__)

_CST = timezone(timedelta(hours=8))


@lru_cache
def local_tz() -> tzinfo:
    """返回本地时区；Windows 未安装 tzdata 时回退到固定 UTC+8。"""
    try:
        return ZoneInfo(settings.LOCAL_TIMEZONE)
    except ZoneInfoNotFoundError:
        logger.warning(
            "时区数据不可用（%s），回退到 Asia/Shanghai 固定 UTC+8；"
            "生产环境请安装 tzdata 或系统时区库",
            settings.LOCAL_TIMEZONE,
        )
        return _CST if settings.LOCAL_TIMEZONE in ("Asia/Shanghai", "Asia/Chongqing") else UTC


def local_now() -> datetime:
    return datetime.now(local_tz())


def to_local(value: datetime | None) -> datetime | None:
    """把数据库读出的时间归一到本地时区；无时区的按 UTC 处理。"""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(local_tz())


def to_utc(value: datetime) -> datetime:
    """无时区输入按本地时间解释，再转 UTC。"""
    if value.tzinfo is None:
        value = value.replace(tzinfo=local_tz())
    return value.astimezone(UTC)


def day_start_utc(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=local_tz()).astimezone(UTC)


def day_bounds_utc(day: date | None = None) -> tuple[datetime, datetime]:
    target = day or local_now().date()
    start = day_start_utc(target)
    return start, start + timedelta(days=1)


def local_today() -> date:
    return local_now().date()
