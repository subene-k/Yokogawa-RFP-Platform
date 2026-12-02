"""RFP chat (Phase 8).

Additive: two new tables (``chat_threads``, ``chat_messages``) and a generated full-text column on
``document_pages`` (``tsv``, GIN index) for RFP-scoped chat retrieval (DATABASE_DESIGN §4). Existing data is not
changed; the generated column is computed from the existing page text.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TSV = "to_tsvector('simple', coalesce(label, '') || ' ' || text)"


def upgrade() -> None:
    op.add_column(
        "document_pages",
        sa.Column("tsv", postgresql.TSVECTOR(), sa.Computed(_TSV, persisted=True), nullable=True),
    )
    op.create_index("ix_document_pages_tsv", "document_pages", ["tsv"], unique=False, postgresql_using="gin")
    op.create_table(
        "chat_threads",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["rfp_id"], ["rfps.id"], name=op.f("fk_chat_threads_rfp_id_rfps"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_chat_threads_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_threads")),
    )
    op.create_index("ix_chat_threads_rfp_user", "chat_threads", ["rfp_id", "user_id", "updated_at"], unique=False)
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("thread_id", sa.UUID(), nullable=False),
        sa.Column("role", sa.String(length=10), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("tool", sa.String(length=16), nullable=True),
        sa.Column("paragraphs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("citations", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("unsupported", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("items", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("dropped_citations", sa.Integer(), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=True),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('user', 'assistant')", name=op.f("ck_chat_messages_role_valid")),
        sa.CheckConstraint("status IN ('ok', 'not_found', 'failed')", name=op.f("ck_chat_messages_status_valid")),
        sa.CheckConstraint(
            "tool IS NULL OR tool IN ('unanswered', 'mandatory', 'gaps', 'key_dates')",
            name=op.f("ck_chat_messages_tool_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["thread_id"], ["chat_threads.id"], name=op.f("fk_chat_messages_thread_id_chat_threads"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_messages")),
    )
    op.create_index("ix_chat_messages_thread_created", "chat_messages", ["thread_id", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_chat_messages_thread_created", table_name="chat_messages")
    op.drop_table("chat_messages")
    op.drop_index("ix_chat_threads_rfp_user", table_name="chat_threads")
    op.drop_table("chat_threads")
    op.drop_index("ix_document_pages_tsv", table_name="document_pages", postgresql_using="gin")
    op.drop_column("document_pages", "tsv")
