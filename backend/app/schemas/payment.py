"""缴费 Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class CreateOrderIn(BaseModel):
    node_id: uuid.UUID


class PaymentOrderOut(BaseModel):
    out_trade_no: str
    node_id: uuid.UUID | None = None
    amount_fen: int
    # 展示金额由服务端算好，前端不再各自做除法
    amount_yuan: str
    channel: str
    status: str
    subject: str
    transaction_id: str = ""
    paid_at: datetime | None = None
    created_at: datetime


class PrepayOut(BaseModel):
    out_trade_no: str
    amount_fen: int
    prepay: dict[str, Any] = Field(default_factory=dict)
