from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import Field

from yrfp.core.schemas import ApiModel
from yrfp.rfps.schemas import UserBrief


class AssignedSection(ApiModel):
    id: str
    path: str
    name: str
    status: str | None
    role: str
    due: date | None
    overdue: bool


class AssignmentRow(ApiModel):
    rfp_id: str
    rfp_title: str
    customer: str | None
    domain_code: str | None
    rfp_due: date | None
    user: UserBrief
    roles: list[str]
    sections: list[AssignedSection]
    total: int  # this user's assigned leaf sections in this RFP
    drafted: int  # of those, answered (drafted, submitted, changes requested or approved)
    approved: int
    review_queue: int  # sections waiting for this user's review (reviewer / owner, status submitted)
    overdue: int
    next_due: date | None
    can_reassign: bool


class Option(ApiModel):
    id: str
    label: str


class AssignmentsOut(ApiModel):
    rows: list[AssignmentRow]
    total_rows: int
    rfps: list[Option]
    users: list[Option]
    customers: list[str]


class ReassignIn(ApiModel):
    rfp_id: str
    from_user_id: str
    to_user_id: str
    section_ids: list[str] | None = Field(default=None, max_length=2000)  # None = all of from-user's sections


class ReassignOut(ApiModel):
    moved: int


class RequestReviewIn(ApiModel):
    user_id: str
    message: str | None = Field(default=None, max_length=500)


class ReviewHistoryItem(ApiModel):
    id: str
    section_id: str
    section_path: str
    section_name: str
    action: str
    comment: str | None
    actor: UserBrief | None
    created_at: datetime


class NotificationOut(ApiModel):
    id: str
    kind: str
    title: str
    body: str
    link: str | None
    rfp_id: str | None
    actor: UserBrief | None
    created_at: datetime
    read: bool


class NotificationsOut(ApiModel):
    items: list[NotificationOut]
    unread: int
    total: int


class MarkReadIn(ApiModel):
    ids: list[str] | None = Field(default=None, max_length=500)
    all: bool = False


class AuditEventOut(ApiModel):
    id: str
    created_at: datetime
    action: str
    entity_type: str
    entity_id: str | None
    actor_id: str | None
    actor_name: str | None
    domain_code: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    request_id: str | None


class NotificationPreferences(ApiModel):
    """Per-user e-mail choices (D-071). In-app notifications are always kept."""

    email_enabled: bool = True
    email_kinds_off: list[str] = Field(default_factory=list, max_length=20)
    reminders_enabled: bool = True


class NotificationPreferencesOut(NotificationPreferences):
    kinds: list[str]
    email_configured: bool
