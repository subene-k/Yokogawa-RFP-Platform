"""Notifications (Phase 7): in-app messages per user, optionally e-mailed.

A notification is created in the same transaction as the event that causes it (assignment, review request, changes
requested, approval, comment, reassignment), never for the person who did it. E-mail delivery happens after commit
in the worker; its outcome is kept on the row (``email_status``) so failures are visible and retried safely.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from yrfp.core.db import Base, utcnow, uuid7

NOTIFICATION_KINDS = (
    "section_assigned",
    "section_reassigned",
    "review_requested",
    "changes_requested",
    "section_approved",
    "comment_added",
    "due_soon",
    "overdue",
)
# Kinds a user may switch off for e-mail (D-071). In-app notifications are always kept.
EMAIL_OPTIONAL_KINDS = NOTIFICATION_KINDS
REMINDER_KINDS = ("due_soon", "overdue")
EMAIL_STATUSES = ("pending", "sent", "skipped", "failed")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(f"kind IN {_in(NOTIFICATION_KINDS)}", name="kind_valid"),
        CheckConstraint(f"email_status IN {_in(EMAIL_STATUSES)}", name="email_status_valid"),
        Index("ix_notifications_user_created", "user_id", "created_at"),
        Index("ix_notifications_email_pending", "email_status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    link: Mapped[str | None] = mapped_column(String(300))  # in-app path, e.g. /rfps/{id}/sections/{sid}
    rfp_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"))
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sections.id", ondelete="CASCADE")
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")
    emailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_error: Mapped[str | None] = mapped_column(String(300))
    email_message_id: Mapped[str | None] = mapped_column(String(100))  # provider id (Mandrill) for support look-ups


class NotificationPreference(Base):
    """Per-user e-mail choice (D-071). No row = defaults (e-mail on for every kind)."""

    __tablename__ = "notification_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    email_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    email_kinds_off: Mapped[list[str]] = mapped_column(ARRAY(String(32)), nullable=False, default=list)
    reminders_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class DueReminder(Base):
    """One row per reminder already sent, so the daily job never repeats one (D-072)."""

    __tablename__ = "due_reminders"
    __table_args__ = (
        CheckConstraint(f"kind IN {_in(REMINDER_KINDS)}", name="kind_valid"),
        UniqueConstraint("section_id", "user_id", "kind", "due_on", name="uq_due_reminders_once"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sections.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    due_on: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
