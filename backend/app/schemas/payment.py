"""缴费 Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class CreateOrderIn(BaseModel):
    node_id: uuid.UUID


class PaymentOrderOut(BaseModel):
    out_trade_no: str = ""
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
    # 应缴金额为 0（绿色通道全额减免）时为 True，此时 out_trade_no 为空、节点已直接完成
    exempted: bool = False


class FeeItemOut(BaseModel):
    id: uuid.UUID
    name: str
    amount_fen: int
    amount_yuan: str
    major_id: uuid.UUID | None = None
    room_type: str = ""
    exempt_for_aid: bool = False


class FeeQuoteOut(BaseModel):
    node_id: uuid.UUID
    amount_fen: int
    amount_yuan: str
    exempted: bool = False
    items: list[FeeItemOut] = Field(default_factory=list)


class PrepayOut(BaseModel):
    out_trade_no: str
    amount_fen: int
    prepay: dict[str, Any] = Field(default_factory=dict)


class PaymentAdminOut(PaymentOrderOut):
    student_no: str = ""
    student_name: str = ""


class RefundIn(BaseModel):
    reason: str = Field(default="", max_length=200)


class FeeItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    amount_fen: int = Field(ge=0)
    major_id: uuid.UUID | None = None
    room_type: str = Field(default="", max_length=20)
    exempt_for_aid: bool = False
    sort_order: int = 0


class FeeItemsIn(BaseModel):
    items: list[FeeItemIn] = Field(default_factory=list)
