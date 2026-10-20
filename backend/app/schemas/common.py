"""公共 Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Message(BaseModel):
    message: str = "操作成功"


class IdResponse(BaseModel):
    id: uuid.UUID


class BulkSortItem(BaseModel):
    id: uuid.UUID
    sort_order: int


class BulkSortRequest(BaseModel):
    items: list[BulkSortItem]


class OptionItem(BaseModel):
    label: str
    value: str


class UploadResult(BaseModel):
    url: str
    file_name: str
    file_size: int
    mime: str


class Timestamped(ORMModel):
    id: uuid.UUID
    created_at: datetime | None = None
    updated_at: datetime | None = None


class Paginated(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    size: int
    pages: int


class ErrorBody(BaseModel):
    code: str
    message: str
    detail: Any = None


class OkResponse(BaseModel):
    success: bool = True
    data: Any = Field(default=None)
