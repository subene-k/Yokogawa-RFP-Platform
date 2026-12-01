"""Requirements extraction and management (Phase 4).

Additive only: new tables for the requirement tree (``sections``), assignees, response versions, comments,
review history (append-only, same trigger as ``audit_events``), extraction status, re-extraction snapshots and
completeness findings. No existing table or row is changed. Reviewed by hand after autogeneration.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "extraction_snapshots",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("restored_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("restored_by", sa.UUID(), nullable=True),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed_by", sa.UUID(), nullable=True),
        sa.ForeignKeyConstraint(
            ["rfp_id"], ["rfps.id"], name=op.f("fk_extraction_snapshots_rfp_id_rfps"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extraction_snapshots")),
    )
    op.create_index("ix_extraction_snapshots_rfp", "extraction_snapshots", ["rfp_id", "created_at"], unique=False)
    op.create_table(
        "rfp_extractions",
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("model", sa.String(length=64), nullable=True),
        sa.Column("provider", sa.String(length=16), nullable=True),
        sa.Column("stats", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("file_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=True),
        sa.Column("requested_by", sa.UUID(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("runs", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'ready', 'failed')", name=op.f("ck_rfp_extractions_status_valid")
        ),
        sa.ForeignKeyConstraint(
            ["rfp_id"], ["rfps.id"], name=op.f("fk_rfp_extractions_rfp_id_rfps"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("rfp_id", name=op.f("pk_rfp_extractions")),
    )
    op.create_table(
        "extraction_findings",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("file_id", sa.UUID(), nullable=True),
        sa.Column("page_no", sa.Integer(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("section_id", sa.UUID(), nullable=True),
        sa.Column("resolved_by", sa.UUID(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('open', 'dismissed', 'added')", name=op.f("ck_extraction_findings_status_valid")
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["rfp_files.id"], name=op.f("fk_extraction_findings_file_id_rfp_files"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["rfp_id"], ["rfps.id"], name=op.f("fk_extraction_findings_rfp_id_rfps"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extraction_findings")),
    )
    op.create_index("ix_extraction_findings_rfp", "extraction_findings", ["rfp_id", "status"], unique=False)
    op.create_table(
        "sections",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("parent_id", sa.UUID(), nullable=True),
        sa.Column("path", sa.String(length=64), nullable=False),
        sa.Column("number", sa.String(length=64), nullable=True),
        sa.Column("depth", sa.Integer(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("node_kind", sa.String(length=8), nullable=False),
        sa.Column("node_role", sa.String(length=24), nullable=False),
        sa.Column("node_role_overridden", sa.Boolean(), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("requirement_text", sa.Text(), nullable=False),
        sa.Column("required_level", sa.String(length=16), nullable=True),
        sa.Column("response_format", sa.String(length=16), nullable=False),
        sa.Column("section_type", sa.String(length=16), nullable=False),
        sa.Column("section_type_overridden", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=True),
        sa.Column("needs_reapproval", sa.Boolean(), nullable=False),
        sa.Column("confidence", sa.Integer(), nullable=True),
        sa.Column("target_date", sa.Date(), nullable=True),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("source_file_id", sa.UUID(), nullable=True),
        sa.Column("source_page_from", sa.Integer(), nullable=True),
        sa.Column("source_page_to", sa.Integer(), nullable=True),
        sa.Column("citations", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("extraction_key", sa.String(length=64), nullable=True),
        sa.Column("extraction_anchor", sa.String(length=400), nullable=True),
        sa.Column("changed_by_extraction_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("previous_text", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("node_kind IN ('group', 'leaf')", name=op.f("ck_sections_node_kind_valid")),
        sa.CheckConstraint(
            "node_role IN ('requirement', 'informational', 'instruction', 'evaluation_criteria')",
            name=op.f("ck_sections_node_role_valid"),
        ),
        sa.CheckConstraint(
            "required_level IS NULL OR required_level IN ('mandatory', 'good_to_have')",
            name=op.f("ck_sections_required_level_valid"),
        ),
        sa.CheckConstraint(
            "response_format IN ('prose', 'yesno', 'grid', 'numeric', 'upload', 'review')",
            name=op.f("ck_sections_response_format_valid"),
        ),
        sa.CheckConstraint(
            "section_type IN ('scope', 'technical', 'compliance', 'commercial', 'legal', 'security', 'quality', 'safety', 'delivery', 'training', 'support', 'admin', 'submission', 'timeline', 'pricing', 'evidence', 'other')",
            name=op.f("ck_sections_section_type_valid"),
        ),
        sa.CheckConstraint("source IN ('extracted', 'manual')", name=op.f("ck_sections_source_valid")),
        sa.CheckConstraint(
            "status IS NULL OR status IN ('pending', 'queued', 'generating', 'drafted', 'submitted', 'changes_requested', 'approved', 'acknowledged', 'confirmed', 'failed')",
            name=op.f("ck_sections_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"], ["sections.id"], name=op.f("fk_sections_parent_id_sections"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["rfp_id"], ["rfps.id"], name=op.f("fk_sections_rfp_id_rfps"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["source_file_id"], ["rfp_files.id"], name=op.f("fk_sections_source_file_id_rfp_files"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sections")),
        sa.UniqueConstraint("rfp_id", "extraction_key", name="uq_sections_rfp_extraction_key"),
    )
    op.create_index(op.f("ix_sections_parent_id"), "sections", ["parent_id"], unique=False)
    op.create_index("ix_sections_status", "sections", ["rfp_id", "status"], unique=False)
    op.create_index("ix_sections_tree", "sections", ["rfp_id", "parent_id", "ordinal"], unique=False)
    op.create_table(
        "responses",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("section_id", sa.UUID(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("parent_response_id", sa.UUID(), nullable=True),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("origin", sa.String(length=16), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "origin IN ('human', 'ai_draft', 'ai_refine', 'library_seed')", name=op.f("ck_responses_origin_valid")
        ),
        sa.ForeignKeyConstraint(
            ["section_id"], ["sections.id"], name=op.f("fk_responses_section_id_sections"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_responses")),
        sa.UniqueConstraint("section_id", "version_no", name="uq_responses_section_version"),
    )
    op.create_index(
        "uq_responses_one_current", "responses", ["section_id"], unique=True, postgresql_where=sa.text("is_current")
    )
    op.create_table(
        "review_actions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("section_id", sa.UUID(), nullable=False),
        sa.Column("response_id", sa.UUID(), nullable=True),
        sa.Column("action", sa.String(length=20), nullable=False),
        sa.Column("actor_id", sa.UUID(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "action IN ('submit', 'approve', 'request_changes', 'confirm', 'reopen')",
            name=op.f("ck_review_actions_action_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["section_id"], ["sections.id"], name=op.f("fk_review_actions_section_id_sections"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_actions")),
    )
    op.create_index("ix_review_actions_section", "review_actions", ["section_id", "created_at"], unique=False)
    op.create_table(
        "section_assignees",
        sa.Column("section_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("assigned_by", sa.UUID(), nullable=True),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('owner', 'contributor', 'reviewer')", name=op.f("ck_section_assignees_role_valid")
        ),
        sa.ForeignKeyConstraint(
            ["section_id"], ["sections.id"], name=op.f("fk_section_assignees_section_id_sections"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_section_assignees_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("section_id", "user_id", "role", name=op.f("pk_section_assignees")),
    )
    op.create_index(op.f("ix_section_assignees_user_id"), "section_assignees", ["user_id"], unique=False)
    op.create_index(
        "uq_section_assignees_one_owner",
        "section_assignees",
        ["section_id"],
        unique=True,
        postgresql_where=sa.text("role = 'owner'"),
    )
    op.create_table(
        "section_comments",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("section_id", sa.UUID(), nullable=False),
        sa.Column("response_id", sa.UUID(), nullable=True),
        sa.Column("parent_comment_id", sa.UUID(), nullable=True),
        sa.Column("author_id", sa.UUID(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("resolved_by", sa.UUID(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["parent_comment_id"],
            ["section_comments.id"],
            name=op.f("fk_section_comments_parent_comment_id_section_comments"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["response_id"],
            ["responses.id"],
            name=op.f("fk_section_comments_response_id_responses"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["section_id"], ["sections.id"], name=op.f("fk_section_comments_section_id_sections"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_section_comments")),
    )
    op.create_index("ix_section_comments_section", "section_comments", ["section_id", "created_at"], unique=False)
    # Review history is immutable (same guard as audit_events and ai_calls).
    op.execute(
        """
        CREATE TRIGGER review_actions_no_update_delete
        BEFORE UPDATE OR DELETE ON review_actions
        FOR EACH ROW EXECUTE FUNCTION audit_events_append_only();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS review_actions_no_update_delete ON review_actions")
    op.drop_index("ix_section_comments_section", table_name="section_comments")
    op.drop_table("section_comments")
    op.drop_index(
        "uq_section_assignees_one_owner", table_name="section_assignees", postgresql_where=sa.text("role = 'owner'")
    )
    op.drop_index(op.f("ix_section_assignees_user_id"), table_name="section_assignees")
    op.drop_table("section_assignees")
    op.drop_index("ix_review_actions_section", table_name="review_actions")
    op.drop_table("review_actions")
    op.drop_index("uq_responses_one_current", table_name="responses", postgresql_where=sa.text("is_current"))
    op.drop_table("responses")
    op.drop_index("ix_sections_tree", table_name="sections")
    op.drop_index("ix_sections_status", table_name="sections")
    op.drop_index(op.f("ix_sections_parent_id"), table_name="sections")
    op.drop_table("sections")
    op.drop_index("ix_extraction_findings_rfp", table_name="extraction_findings")
    op.drop_table("extraction_findings")
    op.drop_table("rfp_extractions")
    op.drop_index("ix_extraction_snapshots_rfp", table_name="extraction_snapshots")
    op.drop_table("extraction_snapshots")
