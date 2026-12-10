"""Master proposal TOC outline (Phase 12).

Additive: master-code columns on ``sections`` (nullable, plus a ``master_code_reviewed`` flag defaulting to false),
``proposal_outlines`` (one per RFP: tender rules and people's decisions on top of the master catalogue) and
``library_assets`` (images extracted from library proposals). Existing data is unchanged.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-10
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.add_column("sections", sa.Column("master_code", sa.String(length=12), nullable=True))
    op.add_column("sections", sa.Column("master_code_source", sa.String(length=8), nullable=True))
    op.add_column(
        "sections",
        sa.Column("master_code_reviewed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_table(
        "proposal_outlines",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("catalog_id", sa.String(length=40), nullable=False),
        sa.Column("catalog_version", sa.Integer(), nullable=False),
        sa.Column("rules", _JSON, nullable=False),
        sa.Column("sections", _JSON, nullable=False),
        sa.Column("order", _JSON, nullable=False),
        sa.Column("buyer_chapters", _JSON, nullable=False),
        sa.Column("cross_refs", _JSON, nullable=False),
        sa.Column("role_owners", _JSON, nullable=False),
        sa.Column("architecture", _JSON, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["rfp_id"], ["rfps.id"], name=op.f("fk_proposal_outlines_rfp_id_rfps"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_proposal_outlines")),
        sa.UniqueConstraint("rfp_id", name="uq_proposal_outlines_rfp"),
    )
    op.create_table(
        "library_assets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("library_item_id", sa.UUID(), nullable=False),
        sa.Column("media_name", sa.String(length=200), nullable=False),
        sa.Column("content_type", sa.String(length=80), nullable=False),
        sa.Column("storage_key", sa.String(length=300), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("caption", sa.Text(), nullable=True),
        sa.Column("heading", sa.String(length=500), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("ocr_text", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["library_item_id"],
            ["library_items.id"],
            name=op.f("fk_library_assets_library_item_id_library_items"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_library_assets")),
        sa.UniqueConstraint("library_item_id", "media_name", name="uq_library_assets_item_media"),
    )
    op.create_index(op.f("ix_library_assets_tenant_id"), "library_assets", ["tenant_id"])
    op.create_index(op.f("ix_library_assets_library_item_id"), "library_assets", ["library_item_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_library_assets_library_item_id"), table_name="library_assets")
    op.drop_index(op.f("ix_library_assets_tenant_id"), table_name="library_assets")
    op.drop_table("library_assets")
    op.drop_table("proposal_outlines")
    op.drop_column("sections", "master_code_reviewed")
    op.drop_column("sections", "master_code_source")
    op.drop_column("sections", "master_code")
