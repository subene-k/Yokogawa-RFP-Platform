from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from yrfp.core.schemas import ApiModel
from yrfp.rfps.schemas import UserBrief

ToolName = Literal["unanswered", "mandatory", "gaps", "key_dates"]


class ThreadIn(ApiModel):
    title: str | None = Field(default=None, max_length=200)


class ThreadPatch(ApiModel):
    title: str = Field(min_length=1, max_length=200)


class ThreadOut(ApiModel):
    id: str
    rfp_id: str
    title: str
    owner: UserBrief | None
    mine: bool
    created_at: datetime
    updated_at: datetime
    message_count: int


class AskIn(ApiModel):
    question: str = Field(min_length=1, max_length=4000)
    tool: ToolName | None = None


class MessageOut(ApiModel):
    id: str
    role: Literal["user", "assistant"]
    content: str
    status: Literal["ok", "not_found", "failed"]
    tool: str | None
    paragraphs: list[str]
    citations: list[dict[str, Any]]
    unsupported: list[int]
    items: list[dict[str, Any]]
    dropped_citations: int
    model: str | None
    error: str | None
    created_at: datetime


class AskOut(ApiModel):
    question: MessageOut
    answer: MessageOut
    thread: ThreadOut


class ChatInfoOut(ApiModel):
    can_chat: bool
    can_view_all: bool
    ai_enabled: bool
    tools: list[ToolName]
