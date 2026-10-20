"""公告与常见问题 Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel, Timestamped


class NoticeCreate(BaseModel):
    campus_id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=200)
    summary: str = ""
    content: str = ""
    notice_type: str = "notice"
    audience: str = "all"
    is_top: bool = False
    status: str = "published"


class NoticeUpdate(BaseModel):
    title: str | None = None
    summary: str | None = None
    content: str | None = None
    notice_type: str | None = None
    audience: str | None = None
    is_top: bool | None = None
    status: str | None = None


class NoticeOut(Timestamped):
    campus_id: uuid.UUID | None = None
    title: str
    summary: str = ""
    content: str = ""
    notice_type: str = "notice"
    audience: str = "all"
    is_top: bool = False
    status: str = "published"
    view_count: int = 0
    published_at: datetime | None = None
    author_name: str = ""


class NoticeBrief(ORMModel):
    id: uuid.UUID
    title: str
    summary: str = ""
    notice_type: str = "notice"
    is_top: bool = False
    published_at: datetime | None = None


class FaqCreate(BaseModel):
    campus_id: uuid.UUID | None = None
    question: str = Field(min_length=2, max_length=300)
    answer: str = Field(min_length=1)
    category: str = "general"
    keywords: str = ""
    sort_order: int = 0
    is_active: bool = True
    is_hot: bool = False


class FaqUpdate(BaseModel):
    question: str | None = None
    answer: str | None = None
    category: str | None = None
    keywords: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    is_hot: bool | None = None


class FaqOut(Timestamped):
    campus_id: uuid.UUID | None = None
    question: str
    answer: str
    category: str = "general"
    keywords: str = ""
    sort_order: int = 0
    hit_count: int = 0
    is_active: bool = True
    is_hot: bool = False


class FaqBrief(ORMModel):
    id: uuid.UUID
    question: str
    category: str = "general"
