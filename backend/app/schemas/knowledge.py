"""知识库与问答 Schema。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel, Timestamped


class KbDocumentOut(Timestamped):
    campus_id: uuid.UUID
    title: str
    category: str = "general"
    file_name: str = ""
    file_type: str = ""
    file_size: int = 0
    status: str = "pending"
    error_message: str = ""
    chunk_count: int = 0
    char_count: int = 0
    version: int = 1
    is_enabled: bool = True
    indexed_at: str = ""
    source_url: str = ""


class KbDocumentUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    category: str | None = None
    is_enabled: bool | None = None
    source_url: str | None = None


class KbChunkOut(ORMModel):
    id: uuid.UUID
    chunk_index: int
    content: str
    heading: str = ""
    page_no: int = 0
    tokens: int = 0
    is_enabled: bool = True


class KbStats(BaseModel):
    document_count: int = 0
    ready_count: int = 0
    failed_count: int = 0
    chunk_count: int = 0
    char_count: int = 0
    total_queries: int = 0
    avg_latency_ms: int = 0
    feedback_up: int = 0
    feedback_down: int = 0


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    campus_id: uuid.UUID | None = None
    top_k: int = Field(default=30, ge=1, le=50)
    rerank_top_n: int = Field(default=8, ge=1, le=20)


class SearchHit(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    content: str
    heading: str = ""
    page_no: int = 0
    score: float = 0.0
    vector_score: float = 0.0
    keyword_score: float = 0.0
    rerank_score: float = 0.0


class SearchResponse(BaseModel):
    query: str
    hits: list[SearchHit] = []
    vector_hits: int = 0
    keyword_hits: int = 0
    latency_ms: int = 0


class Citation(BaseModel):
    index: int
    document_id: uuid.UUID
    document_title: str
    chunk_id: uuid.UUID
    snippet: str
    page_no: int = 0
    score: float = 0.0


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    session_id: uuid.UUID | None = None
    campus_id: uuid.UUID | None = None
    top_k: int | None = None


class ChatMessageOut(ORMModel):
    id: uuid.UUID
    role: str
    content: str
    citations: list[dict] = []
    latency_ms: int = 0
    is_fallback: bool = False
    feedback: int = 0
    created_at: datetime | None = None


class ChatSessionOut(ORMModel):
    id: uuid.UUID
    title: str
    message_count: int = 0
    created_at: datetime | None = None


class FeedbackRequest(BaseModel):
    feedback: int = Field(ge=-1, le=1)


class SuggestItem(BaseModel):
    question: str
    category: str = ""
