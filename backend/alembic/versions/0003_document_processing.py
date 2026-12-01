"""Phase 3: document processing - parsed pages, RFP summaries, AI call log, file processing columns.

Additive only. Hand-reviewed: NOT NULL columns get server defaults so existing files migrate (existing files
become parse_status='pending' and are processed by the next run or "Reprocess"); ai_calls is append-only.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_calls",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("rfp_id", sa.UUID(), nullable=True),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("business_domain_id", sa.UUID(), nullable=True),
        sa.Column("skill", sa.String(length=64), nullable=False),
        sa.Column("tier", sa.String(length=16), nullable=False),
        sa.Column("provider", sa.String(length=16), nullable=True),
        sa.Column("model", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_read_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_write_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(precision=12, scale=6), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("redactions", sa.Integer(), nullable=False),
        sa.Column("injection_flags", sa.Integer(), nullable=False),
        sa.Column("gateway_request_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_calls")),
    )
    op.create_index("ix_ai_calls_rfp", "ai_calls", ["rfp_id"], unique=False)
    op.create_index("ix_ai_calls_tenant_created", "ai_calls", ["tenant_id", "created_at"], unique=False)
    op.create_table(
        "rfp_summaries",
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("model", sa.String(length=64), nullable=True),
        sa.Column("provider", sa.String(length=16), nullable=True),
        sa.Column("source_files", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("truncated", sa.Boolean(), nullable=False),
        sa.Column("dropped_citations", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=True),
        sa.Column("requested_by", sa.UUID(), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'ready', 'failed')", name=op.f("ck_rfp_summaries_status_valid")
        ),
        sa.ForeignKeyConstraint(["rfp_id"], ["rfps.id"], name=op.f("fk_rfp_summaries_rfp_id_rfps"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("rfp_id", name=op.f("pk_rfp_summaries")),
    )
    op.create_table(
        "document_pages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("file_id", sa.UUID(), nullable=False),
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("page_no", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("source IN ('text', 'ocr', 'vision')", name=op.f("ck_document_pages_source_valid")),
        sa.ForeignKeyConstraint(
            ["file_id"], ["rfp_files.id"], name=op.f("fk_document_pages_file_id_rfp_files"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["rfp_id"], ["rfps.id"], name=op.f("fk_document_pages_rfp_id_rfps"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_pages")),
        sa.UniqueConstraint("file_id", "page_no", name="uq_document_pages_file_page"),
    )
    op.create_index("ix_document_pages_rfp", "document_pages", ["rfp_id"], unique=False)
    op.add_column("rfp_files", sa.Column("parent_file_id", sa.UUID(), nullable=True))
    op.add_column(
        "rfp_files", sa.Column("parse_status", sa.String(length=16), nullable=False, server_default="pending")
    )
    op.add_column("rfp_files", sa.Column("parse_error", sa.Text(), nullable=True))
    op.add_column("rfp_files", sa.Column("parsed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("rfp_files", sa.Column("page_count", sa.Integer(), nullable=True))
    op.add_column("rfp_files", sa.Column("text_chars", sa.Integer(), nullable=True))
    op.add_column("rfp_files", sa.Column("ocr_pages", sa.Integer(), nullable=False, server_default="0"))
    op.add_column(
        "rfp_files",
        sa.Column(
            "flags", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
    )
    op.add_column("rfp_files", sa.Column("explainer", sa.Text(), nullable=True))
    op.add_column("rfp_files", sa.Column("explainer_source", sa.String(length=8), nullable=True))
    op.add_column("rfp_files", sa.Column("explainer_confirmed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("rfp_files", sa.Column("explainer_confirmed_by", sa.UUID(), nullable=True))
    op.create_index(op.f("ix_rfp_files_parent_file_id"), "rfp_files", ["parent_file_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_rfp_files_parent_file_id_rfp_files"),
        "rfp_files",
        "rfp_files",
        ["parent_file_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_check_constraint(
        op.f("ck_rfp_files_parse_status_valid"),
        "rfp_files",
        "parse_status IN ('pending', 'processing', 'parsed', 'failed', 'unsupported')",
    )
    # AI call log is append-only (same guard as audit_events).
    op.execute(
        """
        CREATE TRIGGER ai_calls_no_update_delete
        BEFORE UPDATE OR DELETE ON ai_calls
        FOR EACH ROW EXECUTE FUNCTION audit_events_append_only();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS ai_calls_no_update_delete ON ai_calls")
    op.drop_constraint(op.f("ck_rfp_files_parse_status_valid"), "rfp_files", type_="check")
    op.drop_constraint(op.f("fk_rfp_files_parent_file_id_rfp_files"), "rfp_files", type_="foreignkey")
    op.drop_index(op.f("ix_rfp_files_parent_file_id"), table_name="rfp_files")
    op.drop_column("rfp_files", "explainer_confirmed_by")
    op.drop_column("rfp_files", "explainer_confirmed_at")
    op.drop_column("rfp_files", "explainer_source")
    op.drop_column("rfp_files", "explainer")
    op.drop_column("rfp_files", "flags")
    op.drop_column("rfp_files", "ocr_pages")
    op.drop_column("rfp_files", "text_chars")
    op.drop_column("rfp_files", "page_count")
    op.drop_column("rfp_files", "parsed_at")
    op.drop_column("rfp_files", "parse_error")
    op.drop_column("rfp_files", "parse_status")
    op.drop_column("rfp_files", "parent_file_id")
    op.drop_index("ix_document_pages_rfp", table_name="document_pages")
    op.drop_table("document_pages")
    op.drop_table("rfp_summaries")
    op.drop_index("ix_ai_calls_tenant_created", table_name="ai_calls")
    op.drop_index("ix_ai_calls_rfp", table_name="ai_calls")
    op.drop_table("ai_calls")
