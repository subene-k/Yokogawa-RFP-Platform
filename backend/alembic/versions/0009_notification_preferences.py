"""Notification preferences, due-date reminders, provider message id (Phase 7 follow-up: Q-51, Q-52, Q-53).

Additive: two new tables (``notification_preferences``, ``due_reminders``), one nullable column
(``notifications.email_message_id``) and a wider ``kind`` check on ``notifications`` (adds ``due_soon`` and
``overdue``; every existing value stays valid). No data is changed.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD = "('section_assigned', 'section_reassigned', 'review_requested', 'changes_requested', 'section_approved', 'comment_added')"
_NEW = _OLD[:-1] + ", 'due_soon', 'overdue')"


def upgrade() -> None:
    op.add_column("notifications", sa.Column("email_message_id", sa.String(length=100), nullable=True))
    op.drop_constraint(op.f("ck_notifications_kind_valid"), "notifications", type_="check")
    op.create_check_constraint(op.f("ck_notifications_kind_valid"), "notifications", f"kind IN {_NEW}")
    op.create_table(
        "notification_preferences",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("email_enabled", sa.Boolean(), nullable=False),
        sa.Column("email_kinds_off", postgresql.ARRAY(sa.String(length=32)), nullable=False),
        sa.Column("reminders_enabled", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_notification_preferences_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_notification_preferences")),
    )
    op.create_table(
        "due_reminders",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("section_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('due_soon', 'overdue')", name=op.f("ck_due_reminders_kind_valid")),
        sa.ForeignKeyConstraint(
            ["section_id"], ["sections.id"], name=op.f("fk_due_reminders_section_id_sections"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_due_reminders_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_due_reminders")),
        sa.UniqueConstraint("section_id", "user_id", "kind", "due_on", name="uq_due_reminders_once"),
    )


def downgrade() -> None:
    op.drop_table("due_reminders")
    op.drop_table("notification_preferences")
    op.execute("DELETE FROM notifications WHERE kind IN ('due_soon', 'overdue')")
    op.drop_constraint(op.f("ck_notifications_kind_valid"), "notifications", type_="check")
    op.create_check_constraint(op.f("ck_notifications_kind_valid"), "notifications", f"kind IN {_OLD}")
    op.drop_column("notifications", "email_message_id")
