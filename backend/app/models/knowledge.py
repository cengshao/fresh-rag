"""知识库文档、切片与问答记录。"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDMixin

DOC_STATUS = ("pending", "parsing", "indexing", "ready", "failed", "disabled")


class KbDocument(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "kb_documents"

    school_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True
    )
    campus_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("campuses.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), index=True)
    category: Mapped[str] = mapped_column(String(40), default="general", index=True)
    file_name: Mapped[str] = mapped_column(String(255), default="")
    file_path: Mapped[str] = mapped_column(String(500), default="")
    file_type: Mapped[str] = mapped_column(String(20), default="")
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    checksum: Mapped[str] = mapped_column(String(64), default="", index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    error_message: Mapped[str] = mapped_column(Text, default="")
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    source_url: Mapped[str] = mapped_column(String(500), default="")
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    indexed_at: Mapped[str] = mapped_column(String(40), default="")

    chunks: Mapped[list["KbChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class KbChunk(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "kb_chunks"

    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("kb_documents.id", ondelete="CASCADE"), index=True
    )
    # 向量检索直接在 SQL 层按 school_id 预过滤，因此该表必须冗余一列
    school_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), index=True)
    campus_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, default=0)
    content: Mapped[str] = mapped_column(Text)
    # 标题路径，如 "新生报到 > 材料准备 > 档案"
    heading: Mapped[str] = mapped_column(String(400), default="")
    page_no: Mapped[int] = mapped_column(Integer, default=0)
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # python 向量后端使用；pgvector 后端写 rag_vectors 表
    embedding_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    document: Mapped[KbDocument] = relationship(back_populates="chunks")


class ChatSession(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "chat_sessions"

    student_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), index=True, nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    school_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("schools.id", ondelete="CASCADE"), index=True, nullable=True
    )
    campus_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), index=True, nullable=True)
    title: Mapped[str] = mapped_column(String(120), default="新的对话")
    channel: Mapped[str] = mapped_column(String(20), default="h5")  # h5/admin
    message_count: Mapped[int] = mapped_column(Integer, default=0)

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ChatMessage.created_at",
    )


class ChatMessage(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "chat_messages"

    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16), default="user")  # user/assistant/system
    content: Mapped[str] = mapped_column(Text, default="")
    citations: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    model: Mapped[str] = mapped_column(String(60), default="")
    feedback: Mapped[int] = mapped_column(Integer, default=0)  # 1 赞 / -1 踩
    is_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    # 结构化动作（跳地图/上传材料/办理环节），供 H5 渲染卡片按钮
    actions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    # 未命中问题的运营处理结果：faq / document / ignored / 空
    resolved_action: Mapped[str] = mapped_column(String(20), default="")

    session: Mapped[ChatSession] = relationship(back_populates="messages")
