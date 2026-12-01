"""Content Library and AI drafting (Phase 5).

Additive only: library items (one owning domain, optional SHARED), proposal-type links, pages, chunks with a
full-text vector and a 1024-dimensional bge-m3 embedding (HNSW cosine index), tag vocabulary and item tags,
response guidelines per RFP and per domain, bulk draft runs and response citations; new nullable / defaulted
columns on ``responses`` for AI drafts. Existing rows are not changed. Reviewed by hand after autogeneration.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tag_dimensions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("key", sa.String(length=40), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tag_dimensions")),
        sa.UniqueConstraint("tenant_id", "key", name="uq_tag_dimensions_tenant_key"),
    )
    op.create_table(
        "tag_values",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("dimension_id", sa.UUID(), nullable=False),
        sa.Column("business_domain_id", sa.UUID(), nullable=True),
        sa.Column("value", sa.String(length=120), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["dimension_id"],
            ["tag_dimensions.id"],
            name=op.f("fk_tag_values_dimension_id_tag_dimensions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tag_values")),
        sa.UniqueConstraint("dimension_id", "business_domain_id", "value", name="uq_tag_values_value"),
    )
    op.create_index(op.f("ix_tag_values_dimension_id"), "tag_values", ["dimension_id"], unique=False)
    op.create_table(
        "domain_guidelines",
        sa.Column("business_domain_id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("char_length(text) <= 2000", name=op.f("ck_domain_guidelines_text_max_2000")),
        sa.ForeignKeyConstraint(
            ["business_domain_id"],
            ["business_domains.id"],
            name=op.f("fk_domain_guidelines_business_domain_id_business_domains"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("business_domain_id", name=op.f("pk_domain_guidelines")),
    )
    op.create_table(
        "library_items",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("business_domain_id", sa.UUID(), nullable=False),
        sa.Column("is_shared", sa.Boolean(), nullable=False),
        sa.Column("shared_reason", sa.Text(), nullable=True),
        sa.Column("shared_by", sa.UUID(), nullable=True),
        sa.Column("shared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("folder", sa.String(length=500), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column("file_type", sa.String(length=16), nullable=True),
        sa.Column("content_type", sa.String(length=120), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("storage_key", sa.String(length=300), nullable=True),
        sa.Column("scan_status", sa.String(length=16), nullable=True),
        sa.Column("body_text", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("index_status", sa.String(length=16), nullable=False),
        sa.Column("index_error", sa.Text(), nullable=True),
        sa.Column("approval", sa.String(length=12), nullable=False),
        sa.Column("approved_by", sa.UUID(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("root_id", sa.UUID(), nullable=True),
        sa.Column("superseded_by_id", sa.UUID(), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("ocr_pages", sa.Integer(), nullable=False),
        sa.Column("embedding_model", sa.String(length=64), nullable=True),
        sa.Column("indexed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_rfp_id", sa.UUID(), nullable=True),
        sa.Column("source_section_id", sa.UUID(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.UUID(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "approval IN ('draft', 'approved', 'outdated')", name=op.f("ck_library_items_approval_valid")
        ),
        sa.CheckConstraint(
            "index_status IN ('pending', 'processing', 'indexed', 'failed')",
            name=op.f("ck_library_items_index_status_valid"),
        ),
        sa.CheckConstraint("kind IN ('document', 'answer')", name=op.f("ck_library_items_kind_valid")),
        sa.CheckConstraint("source IN ('upload', 'folder', 'rfp_publish')", name=op.f("ck_library_items_source_valid")),
        sa.CheckConstraint("char_length(name) > 0", name=op.f("ck_library_items_name_not_empty")),
        sa.ForeignKeyConstraint(
            ["business_domain_id"],
            ["business_domains.id"],
            name=op.f("fk_library_items_business_domain_id_business_domains"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_library_items")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_library_items_storage_key")),
    )
    op.create_index(op.f("ix_library_items_root_id"), "library_items", ["root_id"], unique=False)
    op.create_index(
        "ix_library_items_scope", "library_items", ["tenant_id", "business_domain_id", "approval"], unique=False
    )
    op.create_index(
        "uq_library_items_domain_sha",
        "library_items",
        ["tenant_id", "business_domain_id", "sha256"],
        unique=True,
        postgresql_where=sa.text("archived_at IS NULL AND sha256 IS NOT NULL AND superseded_by_id IS NULL"),
    )
    op.create_table(
        "library_chunks",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("item_id", sa.UUID(), nullable=False),
        sa.Column("business_domain_id", sa.UUID(), nullable=False),
        sa.Column("is_shared", sa.Boolean(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("page_from", sa.Integer(), nullable=True),
        sa.Column("page_to", sa.Integer(), nullable=True),
        sa.Column("heading", sa.String(length=300), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('simple', coalesce(heading, '') || ' ' || text)", persisted=True),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["item_id"], ["library_items.id"], name=op.f("fk_library_chunks_item_id_library_items"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_library_chunks")),
    )
    op.execute("ALTER TABLE library_chunks ADD COLUMN embedding vector(1024)")
    op.create_index("ix_library_chunks_domain", "library_chunks", ["business_domain_id", "is_shared"], unique=False)
    op.create_index(
        "ix_library_chunks_embedding",
        "library_chunks",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index("ix_library_chunks_item", "library_chunks", ["item_id", "ordinal"], unique=False)
    op.create_index("ix_library_chunks_tsv", "library_chunks", ["tsv"], unique=False, postgresql_using="gin")
    op.create_table(
        "library_item_proposal_types",
        sa.Column("item_id", sa.UUID(), nullable=False),
        sa.Column("proposal_type_id", sa.UUID(), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["library_items.id"],
            name=op.f("fk_library_item_proposal_types_item_id_library_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["proposal_type_id"],
            ["proposal_types.id"],
            name=op.f("fk_library_item_proposal_types_proposal_type_id_proposal_types"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("item_id", "proposal_type_id", name=op.f("pk_library_item_proposal_types")),
    )
    op.create_index(
        op.f("ix_library_item_proposal_types_proposal_type_id"),
        "library_item_proposal_types",
        ["proposal_type_id"],
        unique=False,
    )
    op.create_table(
        "library_item_tags",
        sa.Column("item_id", sa.UUID(), nullable=False),
        sa.Column("tag_value_id", sa.UUID(), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.Column("added_by", sa.UUID(), nullable=True),
        sa.CheckConstraint("source IN ('ai', 'human')", name=op.f("ck_library_item_tags_source_valid")),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["library_items.id"],
            name=op.f("fk_library_item_tags_item_id_library_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tag_value_id"],
            ["tag_values.id"],
            name=op.f("fk_library_item_tags_tag_value_id_tag_values"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("item_id", "tag_value_id", name=op.f("pk_library_item_tags")),
    )
    op.create_index(op.f("ix_library_item_tags_tag_value_id"), "library_item_tags", ["tag_value_id"], unique=False)
    op.create_table(
        "library_pages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("item_id", sa.UUID(), nullable=False),
        sa.Column("page_no", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.ForeignKeyConstraint(
            ["item_id"], ["library_items.id"], name=op.f("fk_library_pages_item_id_library_items"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_library_pages")),
        sa.UniqueConstraint("item_id", "page_no", name="uq_library_pages_item_page"),
    )
    op.create_table(
        "draft_runs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("section_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("done_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("failed_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('running', 'paused', 'done', 'cancelled')", name=op.f("ck_draft_runs_status_valid")
        ),
        sa.ForeignKeyConstraint(["rfp_id"], ["rfps.id"], name=op.f("fk_draft_runs_rfp_id_rfps"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_draft_runs")),
    )
    op.create_index("ix_draft_runs_rfp", "draft_runs", ["rfp_id", "created_at"], unique=False)
    op.create_table(
        "rfp_guidelines",
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("char_length(text) <= 2000", name=op.f("ck_rfp_guidelines_text_max_2000")),
        sa.ForeignKeyConstraint(
            ["rfp_id"], ["rfps.id"], name=op.f("fk_rfp_guidelines_rfp_id_rfps"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("rfp_id", name=op.f("pk_rfp_guidelines")),
    )
    op.create_table(
        "response_citations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("response_id", sa.UUID(), nullable=False),
        sa.Column("paragraph", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=8), nullable=False),
        sa.Column("chunk_id", sa.UUID(), nullable=True),
        sa.Column("item_id", sa.UUID(), nullable=True),
        sa.Column("item_name", sa.String(length=300), nullable=False),
        sa.Column("page_from", sa.Integer(), nullable=True),
        sa.Column("snippet", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["chunk_id"],
            ["library_chunks.id"],
            name=op.f("fk_response_citations_chunk_id_library_chunks"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["response_id"],
            ["responses.id"],
            name=op.f("fk_response_citations_response_id_responses"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_response_citations")),
    )
    op.create_index("ix_response_citations_response", "response_citations", ["response_id"], unique=False)
    op.add_column(
        "responses",
        sa.Column(
            "gaps", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
    )
    op.add_column(
        "responses",
        sa.Column(
            "unsupported",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column("responses", sa.Column("confidence", sa.Integer(), nullable=True))
    op.add_column("responses", sa.Column("model", sa.String(length=64), nullable=True))
    op.add_column("responses", sa.Column("refine_instruction", sa.Text(), nullable=True))
    op.add_column("responses", sa.Column("guideline_version", sa.Integer(), nullable=True))
    op.add_column(
        "responses", sa.Column("dropped_citations", sa.Integer(), server_default=sa.text("0"), nullable=False)
    )
    op.add_column("responses", sa.Column("seed_item_id", sa.UUID(), nullable=True))
    op.add_column("sections", sa.Column("draft_error", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("sections", "draft_error")
    op.drop_column("responses", "seed_item_id")
    op.drop_column("responses", "dropped_citations")
    op.drop_column("responses", "guideline_version")
    op.drop_column("responses", "refine_instruction")
    op.drop_column("responses", "model")
    op.drop_column("responses", "confidence")
    op.drop_column("responses", "unsupported")
    op.drop_column("responses", "gaps")
    op.drop_index("ix_response_citations_response", table_name="response_citations")
    op.drop_table("response_citations")
    op.drop_table("rfp_guidelines")
    op.drop_index("ix_draft_runs_rfp", table_name="draft_runs")
    op.drop_table("draft_runs")
    op.drop_table("library_pages")
    op.drop_index(op.f("ix_library_item_tags_tag_value_id"), table_name="library_item_tags")
    op.drop_table("library_item_tags")
    op.drop_index(op.f("ix_library_item_proposal_types_proposal_type_id"), table_name="library_item_proposal_types")
    op.drop_table("library_item_proposal_types")
    op.drop_index("ix_library_chunks_tsv", table_name="library_chunks", postgresql_using="gin")
    op.drop_index("ix_library_chunks_item", table_name="library_chunks")
    op.drop_index(
        "ix_library_chunks_embedding",
        table_name="library_chunks",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.drop_index("ix_library_chunks_domain", table_name="library_chunks")
    op.drop_table("library_chunks")
    op.drop_index(
        "uq_library_items_domain_sha",
        table_name="library_items",
        postgresql_where=sa.text("archived_at IS NULL AND sha256 IS NOT NULL AND superseded_by_id IS NULL"),
    )
    op.drop_index("ix_library_items_scope", table_name="library_items")
    op.drop_index(op.f("ix_library_items_root_id"), table_name="library_items")
    op.drop_table("library_items")
    op.drop_table("domain_guidelines")
    op.drop_index(op.f("ix_tag_values_dimension_id"), table_name="tag_values")
    op.drop_table("tag_values")
    op.drop_table("tag_dimensions")
