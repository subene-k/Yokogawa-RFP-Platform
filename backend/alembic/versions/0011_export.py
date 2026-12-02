"""Export templates and exports (Phase 9).

Additive: four new tables — ``export_templates`` (uploaded Word masters, versioned by ``family_id``),
``template_sections`` and ``template_placeholders`` (the manifest) and ``exports`` (generated versions per RFP).
No existing table changes.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSONB = postgresql.JSONB(astext_type=sa.Text())
_BINDINGS = (
    "rfp.title",
    "rfp.customer",
    "rfp.reference_number",
    "rfp.vertical",
    "rfp.due_date",
    "rfp.owner",
    "rfp.domain",
    "today",
    "actor.name",
    "export.version",
    "ask",
    "constant",
    "remove",
)


def _in(values: Sequence[str]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.create_table(
        "export_templates",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("business_domain_id", sa.UUID(), nullable=False),
        sa.Column("is_shared", sa.Boolean(), nullable=False),
        sa.Column("family_id", sa.UUID(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("supersedes_id", sa.UUID(), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("proposal_type_codes", postgresql.ARRAY(sa.String(length=32)), server_default="{}", nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=300), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("analysis_error", sa.Text(), nullable=True),
        sa.Column("archetype", sa.String(length=12), nullable=False),
        sa.Column("styles", _JSONB, nullable=False),
        sa.Column("boilerplate", _JSONB, nullable=False),
        sa.Column("settings", _JSONB, nullable=False),
        sa.Column("warnings", _JSONB, nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("analysed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_by", sa.UUID(), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.UUID(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('needs_review', 'ready', 'failed', 'unsupported')",
            name=op.f("ck_export_templates_status_valid"),
        ),
        sa.CheckConstraint("archetype IN ('skeleton', 'master')", name=op.f("ck_export_templates_archetype_valid")),
        sa.ForeignKeyConstraint(
            ["business_domain_id"],
            ["business_domains.id"],
            name=op.f("fk_export_templates_business_domain_id_business_domains"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_export_templates")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_export_templates_storage_key")),
    )
    op.create_index("ix_export_templates_family", "export_templates", ["family_id", "version_no"], unique=False)
    op.create_index(
        "uq_export_templates_default",
        "export_templates",
        ["tenant_id", "business_domain_id"],
        unique=True,
        postgresql_where=sa.text("is_default AND archived_at IS NULL"),
    )
    op.create_table(
        "template_sections",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("template_id", sa.UUID(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("heading_text", sa.String(length=500), nullable=False),
        sa.Column("heading_level", sa.Integer(), nullable=False),
        sa.Column("style_name", sa.String(length=120), nullable=True),
        sa.Column("body_chars", sa.Integer(), nullable=False),
        sa.Column("subheadings", _JSONB, nullable=False),
        sa.Column("guidance", sa.Text(), nullable=False),
        sa.Column("guidance_source", sa.String(length=8), nullable=False),
        sa.Column("fill_mode", sa.String(length=20), nullable=False),
        sa.Column("is_optional", sa.Boolean(), nullable=False),
        sa.Column("is_excluded", sa.Boolean(), nullable=False),
        sa.Column("requirement_types", postgresql.ARRAY(sa.String(length=16)), server_default="{}", nullable=False),
        sa.Column("edited", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "fill_mode IN ('synthesise', 'keep', 'placeholders_only', 'responses')",
            name=op.f("ck_template_sections_fill_mode_valid"),
        ),
        sa.CheckConstraint(
            "guidance_source IN ('title', 'ai', 'human')", name=op.f("ck_template_sections_guidance_source_valid")
        ),
        sa.ForeignKeyConstraint(
            ["template_id"],
            ["export_templates.id"],
            name=op.f("fk_template_sections_template_id_export_templates"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_template_sections")),
    )
    op.create_index("ix_template_sections_template", "template_sections", ["template_id", "ordinal"], unique=False)
    op.create_table(
        "template_placeholders",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("template_id", sa.UUID(), nullable=False),
        sa.Column("token", sa.String(length=200), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("binding", sa.String(length=24), nullable=False),
        sa.Column("constant_value", sa.Text(), nullable=True),
        sa.Column("occurrences", sa.Integer(), nullable=False),
        sa.Column("edited", sa.Boolean(), nullable=False),
        sa.CheckConstraint(f"binding IN {_in(_BINDINGS)}", name=op.f("ck_template_placeholders_binding_valid")),
        sa.ForeignKeyConstraint(
            ["template_id"],
            ["export_templates.id"],
            name=op.f("fk_template_placeholders_template_id_export_templates"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_template_placeholders")),
    )
    op.create_index("uq_template_placeholders_token", "template_placeholders", ["template_id", "token"], unique=True)
    op.create_table(
        "exports",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("template_id", sa.UUID(), nullable=True),
        sa.Column("template_name", sa.String(length=200), nullable=True),
        sa.Column("template_version_no", sa.Integer(), nullable=True),
        sa.Column("template_sha256", sa.String(length=64), nullable=True),
        sa.Column("source_file_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("pdf_status", sa.String(length=12), nullable=False),
        sa.Column("options", _JSONB, nullable=False),
        sa.Column("values", _JSONB, nullable=False),
        sa.Column("validation", _JSONB, nullable=False),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("override_by", sa.UUID(), nullable=True),
        sa.Column("docx_key", sa.String(length=300), nullable=True),
        sa.Column("pdf_key", sa.String(length=300), nullable=True),
        sa.Column("xlsx_key", sa.String(length=300), nullable=True),
        sa.Column("output_sha256", sa.String(length=64), nullable=True),
        sa.Column("stats", _JSONB, nullable=False),
        sa.Column("snapshot", _JSONB, nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("published_item_id", sa.UUID(), nullable=True),
        sa.Column("job_id", sa.UUID(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.UUID(), nullable=True),
        sa.CheckConstraint("kind IN ('proposal', 'questionnaire')", name=op.f("ck_exports_kind_valid")),
        sa.CheckConstraint(
            "status IN ('queued', 'rendering', 'ready', 'failed')", name=op.f("ck_exports_status_valid")
        ),
        sa.CheckConstraint(
            "pdf_status IN ('none', 'pending', 'ready', 'failed', 'unavailable')",
            name=op.f("ck_exports_pdf_status_valid"),
        ),
        sa.ForeignKeyConstraint(["rfp_id"], ["rfps.id"], name=op.f("fk_exports_rfp_id_rfps"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["template_id"],
            ["export_templates.id"],
            name=op.f("fk_exports_template_id_export_templates"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_file_id"], ["rfp_files.id"], name=op.f("fk_exports_source_file_id_rfp_files"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_exports")),
    )
    op.create_index("ix_exports_rfp", "exports", ["rfp_id", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_exports_rfp", table_name="exports")
    op.drop_table("exports")
    op.drop_index("uq_template_placeholders_token", table_name="template_placeholders")
    op.drop_table("template_placeholders")
    op.drop_index("ix_template_sections_template", table_name="template_sections")
    op.drop_table("template_sections")
    op.drop_index("uq_export_templates_default", table_name="export_templates")
    op.drop_index("ix_export_templates_family", table_name="export_templates")
    op.drop_table("export_templates")
