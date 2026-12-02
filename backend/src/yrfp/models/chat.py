"""RFP chat (Phase 8): threads per user per RFP and their messages.

A thread belongs to one user and one RFP. Access is checked on every request (RFP visibility, ``use_chat``);
other users' threads are readable only with ``view_all_chat_threads``. Answers cite only what retrieval supplied:
RFP pages (``P``), requirements of this RFP (``Q``) and approved library passages of the RFP's domains (``L``).
Deterministic tools (unanswered, mandatory, gaps, key dates) answer from the database without AI.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from yrfp.core.db import Base, utcnow, uuid7

MESSAGE_ROLES = ("user", "assistant")
MESSAGE_STATUSES = ("ok", "not_found", "failed")
CHAT_TOOLS = ("unanswered", "mandatory", "gaps", "key_dates")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


class ChatThread(Base):
    __tablename__ = "chat_threads"
    __table_args__ = (Index("ix_chat_threads_rfp_user", "rfp_id", "user_id", "updated_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="New chat")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint(f"role IN {_in(MESSAGE_ROLES)}", name="role_valid"),
        CheckConstraint(f"status IN {_in(MESSAGE_STATUSES)}", name="status_valid"),
        CheckConstraint(f"tool IS NULL OR tool IN {_in(CHAT_TOOLS)}", name="tool_valid"),
        Index("ix_chat_messages_thread_created", "thread_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    thread_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("chat_threads.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(10), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="ok")
    tool: Mapped[str | None] = mapped_column(String(16))
    # Assistant answers: paragraphs (list of str), citations [{label, kind, paragraph, ...}], unsupported paragraph
    # indexes, tool rows. Kept as JSON so the transcript shows exactly what the user saw.
    paragraphs: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    citations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    unsupported: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    dropped_citations: Mapped[int] = mapped_column(nullable=False, default=0)
    model: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
