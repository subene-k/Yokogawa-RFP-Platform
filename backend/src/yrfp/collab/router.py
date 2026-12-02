"""Phase 7 API: assignments, reassignment, review requests, review history, notifications."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from yrfp.auth.deps import CurrentPrincipal, DbSession
from yrfp.collab import service
from yrfp.collab.schemas import (
    AssignmentsOut,
    MarkReadIn,
    NotificationPreferences,
    NotificationPreferencesOut,
    NotificationsOut,
    ReassignIn,
    ReassignOut,
    RequestReviewIn,
    ReviewHistoryItem,
)
from yrfp.core.schemas import ApiModel

router = APIRouter(tags=["collaboration"])


@router.get("/assignments", response_model=AssignmentsOut)
def assignments(
    principal: CurrentPrincipal,
    db: DbSession,
    domain: Annotated[str | None, Query(max_length=16)] = None,
    rfp_id: Annotated[str | None, Query(alias="rfpId")] = None,
    assignee: Annotated[str | None, Query(description='user id or "me"')] = None,
    customer: Annotated[str | None, Query(max_length=300)] = None,
    role: Literal["owner", "contributor", "reviewer"] | None = None,
    overdue: bool = False,
) -> AssignmentsOut:
    return service.assignments(
        db,
        principal,
        domain=domain,
        rfp_id=rfp_id,
        assignee=assignee,
        customer=customer,
        role=role,
        overdue_only=overdue,
    )


@router.post("/assignments/reassign", response_model=ReassignOut)
def reassign(body: ReassignIn, principal: CurrentPrincipal, db: DbSession) -> ReassignOut:
    return ReassignOut(moved=service.reassign(db, principal, body))


@router.post("/sections/{section_id}/request-review", status_code=204)
def request_review(section_id: uuid.UUID, body: RequestReviewIn, principal: CurrentPrincipal, db: DbSession) -> None:
    service.request_review(db, principal, section_id, body.user_id, body.message)


@router.get("/rfps/{rfp_id}/reviews", response_model=list[ReviewHistoryItem])
def review_history(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> list[ReviewHistoryItem]:
    return service.review_history(db, principal, rfp_id)


@router.get("/notifications", response_model=NotificationsOut)
def notifications(
    principal: CurrentPrincipal,
    db: DbSession,
    unread_only: Annotated[bool, Query(alias="unreadOnly")] = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NotificationsOut:
    return service.notifications(db, principal, unread_only=unread_only, limit=limit, offset=offset)


class MarkedOut(ApiModel):
    marked: int


@router.post("/notifications/read", response_model=MarkedOut)
def mark_read(body: MarkReadIn, principal: CurrentPrincipal, db: DbSession) -> MarkedOut:
    return MarkedOut(marked=service.mark_read(db, principal, body.ids, body.all))


@router.get("/notifications/preferences", response_model=NotificationPreferencesOut)
def get_preferences(principal: CurrentPrincipal, db: DbSession) -> NotificationPreferencesOut:
    return service.get_preferences(db, principal)


@router.put("/notifications/preferences", response_model=NotificationPreferencesOut)
def set_preferences(
    body: NotificationPreferences, principal: CurrentPrincipal, db: DbSession
) -> NotificationPreferencesOut:
    return service.set_preferences(db, principal, body)
