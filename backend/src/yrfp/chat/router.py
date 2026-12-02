"""Phase 8 API: RFP chat threads and messages."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from yrfp.ai.client import get_ai_client
from yrfp.auth.deps import AppSettings, CurrentPrincipal, DbSession
from yrfp.chat import service
from yrfp.chat.schemas import AskIn, AskOut, ChatInfoOut, MessageOut, ThreadIn, ThreadOut, ThreadPatch

router = APIRouter(tags=["chat"])


@router.get("/chat/info", response_model=ChatInfoOut)
def chat_info(principal: CurrentPrincipal, settings: AppSettings) -> ChatInfoOut:
    return service.info(principal, settings.ai_enabled)


@router.get("/rfps/{rfp_id}/chat/threads", response_model=list[ThreadOut])
def list_threads(
    rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, everyone: bool = False
) -> list[ThreadOut]:
    return service.list_threads(db, principal, rfp_id, everyone=everyone)


@router.post("/rfps/{rfp_id}/chat/threads", response_model=ThreadOut, status_code=201)
def create_thread(rfp_id: uuid.UUID, body: ThreadIn, principal: CurrentPrincipal, db: DbSession) -> ThreadOut:
    return service.create_thread(db, principal, rfp_id, body.title)


@router.patch("/chat/threads/{thread_id}", response_model=ThreadOut)
def rename_thread(thread_id: uuid.UUID, body: ThreadPatch, principal: CurrentPrincipal, db: DbSession) -> ThreadOut:
    return service.rename_thread(db, principal, thread_id, body.title)


@router.delete("/chat/threads/{thread_id}", status_code=204)
def delete_thread(thread_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> None:
    service.delete_thread(db, principal, thread_id)


@router.get("/chat/threads/{thread_id}/messages", response_model=list[MessageOut])
def list_messages(thread_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> list[MessageOut]:
    return service.messages(db, principal, thread_id)


@router.post("/chat/threads/{thread_id}/messages", response_model=AskOut)
def ask(thread_id: uuid.UUID, body: AskIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> AskOut:
    """Answers synchronously (no streaming in v1, D-075): a quick action or a cited AI answer."""
    ai = get_ai_client(settings) if settings.ai_enabled else None
    return service.ask(db, principal, ai, thread_id, body)
