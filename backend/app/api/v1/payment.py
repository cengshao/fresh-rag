"""第三方支付回调。

这个路由**不能带鉴权**：是支付平台调我们，不是我们调平台。身份靠验签保证。
（真实微信 V3 用 RSA + 平台证书，mock 网关用 HMAC；验签逻辑都在 provider 里。）
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.session import get_db
from app.services.payment import handle_notify

router = APIRouter(prefix="/payment", tags=["支付回调"])
logger = get_logger(__name__)


@router.post("/notify/{channel}", summary="支付结果回调")
async def notify(
    channel: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    raw = await request.body()
    headers = {k.lower(): v for k, v in request.headers.items()}

    first = await handle_notify(db, channel, headers, raw)
    await db.commit()

    # 平台约定：处理成功必须回 SUCCESS，否则会持续重试；
    # 重复回调走同一个 SUCCESS，靠 apply_paid 的条件更新保证只入账一次。
    return {"code": "SUCCESS", "message": "OK" if first else "REPEAT"}
