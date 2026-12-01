"""Proposal types (DES-Blending, DES-TMS, RSBM) and the RFP <-> proposal type link.

Additive only. Existing tenants get the three default types for the domains they have. Existing RSBM RFPs are
linked to the RSBM type (unambiguous). Existing DES RFPs are left without a type, because Blending vs TMS cannot be
inferred; the UI asks the RFP owner to choose. ``rfps.business_domain_id`` stays as the RFP's lead domain.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-01
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Snapshot of the defaults at the time of this migration (the seed keeps its own, editable copy).
_DEFAULTS = [
    ("DES-BLENDING", "DES - Blending", "DES", "On-line / in-line blending automation proposals (AMB- references)."),
    ("DES-TMS", "DES - TMS", "DES", "Terminal management / terminal automation proposals (TLS- references)."),
    ("RSBM", "RSBM", "RSBM", "Process control and safety system proposals."),
]


def upgrade() -> None:
    op.create_table(
        "proposal_types",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("business_domain_id", sa.UUID(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("ai_context", sa.Text(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_domain_id"],
            ["business_domains.id"],
            name=op.f("fk_proposal_types_business_domain_id_business_domains"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_proposal_types_tenant_id_tenants"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_proposal_types")),
        sa.UniqueConstraint("tenant_id", "code", name="uq_proposal_types_tenant_code"),
    )
    op.create_index(op.f("ix_proposal_types_tenant_id"), "proposal_types", ["tenant_id"], unique=False)
    op.create_index(
        op.f("ix_proposal_types_business_domain_id"), "proposal_types", ["business_domain_id"], unique=False
    )
    op.create_table(
        "rfp_proposal_types",
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("proposal_type_id", sa.UUID(), nullable=False),
        sa.Column("added_by", sa.UUID(), nullable=True),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["proposal_type_id"],
            ["proposal_types.id"],
            name=op.f("fk_rfp_proposal_types_proposal_type_id_proposal_types"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["rfp_id"], ["rfps.id"], name=op.f("fk_rfp_proposal_types_rfp_id_rfps"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("rfp_id", "proposal_type_id", name=op.f("pk_rfp_proposal_types")),
    )
    op.create_index(
        op.f("ix_rfp_proposal_types_proposal_type_id"), "rfp_proposal_types", ["proposal_type_id"], unique=False
    )

    # Data: default types for existing tenants, and link existing RSBM RFPs to the RSBM type.
    conn = op.get_bind()
    now = datetime.now(UTC)
    domains = conn.execute(sa.text("SELECT id, tenant_id, code FROM business_domains")).all()
    by_tenant: dict[object, dict[str, object]] = {}
    for d_id, t_id, code in domains:
        by_tenant.setdefault(t_id, {})[code] = d_id
    pt = sa.table(
        "proposal_types",
        sa.column("id", sa.UUID()),
        sa.column("tenant_id", sa.UUID()),
        sa.column("business_domain_id", sa.UUID()),
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("description", sa.Text()),
        sa.column("sort_order", sa.Integer()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    for tenant_id, codes in by_tenant.items():
        for i, (code, name, domain_code, desc) in enumerate(_DEFAULTS):
            if domain_code not in codes:
                continue
            conn.execute(
                pt.insert().values(
                    id=uuid.uuid4(),
                    tenant_id=tenant_id,
                    business_domain_id=codes[domain_code],
                    code=code,
                    name=name,
                    description=desc,
                    sort_order=i,
                    created_at=now,
                    updated_at=now,
                )
            )
    conn.execute(
        sa.text(
            "INSERT INTO rfp_proposal_types (rfp_id, proposal_type_id, added_at) "
            "SELECT r.id, p.id, :now FROM rfps r "
            "JOIN business_domains d ON d.id = r.business_domain_id AND d.code = 'RSBM' "
            "JOIN proposal_types p ON p.tenant_id = r.tenant_id AND p.code = 'RSBM'"
        ),
        {"now": now},
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_rfp_proposal_types_proposal_type_id"), table_name="rfp_proposal_types")
    op.drop_table("rfp_proposal_types")
    op.drop_index(op.f("ix_proposal_types_business_domain_id"), table_name="proposal_types")
    op.drop_index(op.f("ix_proposal_types_tenant_id"), table_name="proposal_types")
    op.drop_table("proposal_types")
