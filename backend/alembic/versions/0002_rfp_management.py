"""Phase 2: RFPs, RFP team members and RFP files (additive only).

Reviewed by hand after autogeneration. New permissions (view_all_rfps, manage_rfps) are inserted by the
idempotent seed (python -m yrfp.seed), which runs after migrations.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rfps",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("business_domain_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("customer", sa.String(length=300), nullable=True),
        sa.Column("vertical", sa.String(length=120), nullable=True),
        sa.Column("reference_number", sa.String(length=120), nullable=True),
        sa.Column("tender_type", sa.String(length=32), nullable=True),
        sa.Column("brief", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=True),
        sa.Column("outcome_reason", sa.Text(), nullable=True),
        sa.Column("outcome_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("owner_user_id", sa.UUID(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.UUID(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "outcome IS NULL OR outcome IN ('won', 'lost', 'no_decision')", name=op.f("ck_rfps_outcome_valid")
        ),
        sa.CheckConstraint(
            "status IN ('new', 'extracting', 'extracted', 'drafting', 'in_progress', 'in_review', 'approved', 'submitted')",
            name=op.f("ck_rfps_status_valid"),
        ),
        sa.CheckConstraint(
            "tender_type IS NULL OR tender_type IN ('RFP', 'RFQ', 'RFI', 'Tender', 'EOI', 'Budgetary', 'Other')",
            name=op.f("ck_rfps_tender_type_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["business_domain_id"],
            ["business_domains.id"],
            name=op.f("fk_rfps_business_domain_id_business_domains"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"], ["users.id"], name=op.f("fk_rfps_owner_user_id_users"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_rfps_tenant_id_tenants"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rfps")),
    )
    op.create_index(op.f("ix_rfps_owner_user_id"), "rfps", ["owner_user_id"], unique=False)
    op.create_index("ix_rfps_scope", "rfps", ["tenant_id", "business_domain_id", "status", "due_at"], unique=False)
    op.create_index("ix_rfps_updated", "rfps", ["tenant_id", "updated_at"], unique=False)
    op.create_table(
        "rfp_files",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("file_type", sa.String(length=16), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=300), nullable=False),
        sa.Column("scan_status", sa.String(length=16), nullable=False),
        sa.Column("include_in_extraction", sa.Boolean(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_by", sa.UUID(), nullable=True),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removed_by", sa.UUID(), nullable=True),
        sa.Column("uploaded_by", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('main', 'tender_file', 'knowledge_base', 'reference_only')", name=op.f("ck_rfp_files_role_valid")
        ),
        sa.CheckConstraint(
            "scan_status IN ('pending', 'clean', 'infected', 'failed', 'skipped')",
            name=op.f("ck_rfp_files_scan_status_valid"),
        ),
        sa.ForeignKeyConstraint(["rfp_id"], ["rfps.id"], name=op.f("fk_rfp_files_rfp_id_rfps"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rfp_files")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_rfp_files_storage_key")),
    )
    op.create_index("ix_rfp_files_rfp", "rfp_files", ["rfp_id", "created_at"], unique=False)
    op.create_index(
        "uq_rfp_files_one_main",
        "rfp_files",
        ["rfp_id"],
        unique=True,
        postgresql_where=sa.text("role = 'main' AND removed_at IS NULL"),
    )
    op.create_table(
        "rfp_members",
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("added_by", sa.UUID(), nullable=True),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('owner', 'contributor', 'reviewer')", name=op.f("ck_rfp_members_role_valid")),
        sa.ForeignKeyConstraint(["rfp_id"], ["rfps.id"], name=op.f("fk_rfp_members_rfp_id_rfps"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_rfp_members_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("rfp_id", "user_id", name=op.f("pk_rfp_members")),
    )
    op.create_index(op.f("ix_rfp_members_user_id"), "rfp_members", ["user_id"], unique=False)
    op.create_index(
        "uq_rfp_members_one_owner", "rfp_members", ["rfp_id"], unique=True, postgresql_where=sa.text("role = 'owner'")
    )


def downgrade() -> None:
    op.drop_index("uq_rfp_members_one_owner", table_name="rfp_members", postgresql_where=sa.text("role = 'owner'"))
    op.drop_index(op.f("ix_rfp_members_user_id"), table_name="rfp_members")
    op.drop_table("rfp_members")
    op.drop_index(
        "uq_rfp_files_one_main",
        table_name="rfp_files",
        postgresql_where=sa.text("role = 'main' AND removed_at IS NULL"),
    )
    op.drop_index("ix_rfp_files_rfp", table_name="rfp_files")
    op.drop_table("rfp_files")
    op.drop_index("ix_rfps_updated", table_name="rfps")
    op.drop_index("ix_rfps_scope", table_name="rfps")
    op.drop_index(op.f("ix_rfps_owner_user_id"), table_name="rfps")
    op.drop_table("rfps")
