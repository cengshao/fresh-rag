"""轻量告警：webhook + 去重，避免故障时把群机器人打爆。"""

from __future__ import annotations

import asyncio
import time

import httpx

from app.core.config import settings
from app.core.log_context import request_id_var
from app.core.logging import get_logger

logger = get_logger(__name__)
_DEDUPE: dict[str, float] = {}
_DEDUPE_SECONDS = 60


async def send_alert(title: str, detail: str = "", key: str = "") -> None:
    if not settings.ALERT_WEBHOOK:
        return
    dedupe_key = key or title
    now = time.time()
    last = _DEDUPE.get(dedupe_key)
    if last and now - last < _DEDUPE_SECONDS:
        return
    _DEDUPE[dedupe_key] = now
    payload = {
        "msgtype": "text",
        "text": {
            "content": (
                f"[{settings.APP_NAME}] {title}\n"
                f"env={settings.ENV} request_id={request_id_var.get() or '-'}\n{detail}"
            )[:1800]
        },
    }
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            await client.post(settings.ALERT_WEBHOOK, json=payload)
    except Exception as exc:  # 告警失败不能影响主流程
        logger.warning("告警发送失败: %s", exc)


def schedule_alert(title: str, detail: str = "", key: str = "") -> None:
    """在请求/后台协程中异步发送，不阻塞调用方。"""
    try:
        asyncio.get_running_loop().create_task(send_alert(title, detail, key))
    except RuntimeError:
        logger.warning("没有事件循环，跳过告警：%s", title)
