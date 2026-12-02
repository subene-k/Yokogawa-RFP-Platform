"""Settings & analytics (Phase 10).

Additive: evaluation criteria sets (versioned per domain), criteria, pillars and RFP scorecards; three nullable
outcome-detail columns on ``rfps`` (reason code, competitor, price position). Existing data is unchanged.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("rfps", sa.Column("outcome_reason_code", sa.String(length=40), nullable=True))
    op.add_column("rfps", sa.Column("outcome_competitor", sa.String(length=200), nullable=True))
    op.add_column("rfps", sa.Column("outcome_price_position", sa.String(length=16), nullable=True))
    op.create_table(
        "eval_criteria_sets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("business_domain_id", sa.UUID(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_domain_id"],
            ["business_domains.id"],
            name=op.f("fk_eval_criteria_sets_business_domain_id_business_domains"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_eval_criteria_sets")),
    )
    op.create_index(
        "uq_eval_criteria_sets_current",
        "eval_criteria_sets",
        ["tenant_id", "business_domain_id"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )
    op.create_table(
        "eval_criteria",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("set_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("weight", sa.Numeric(5, 2), nullable=False),
        sa.Column("min_score", sa.Integer(), nullable=False),
        sa.Column("max_score", sa.Integer(), nullable=False),
        sa.Column("color", sa.String(length=7), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.CheckConstraint("weight >= 0 AND weight <= 100", name=op.f("ck_eval_criteria_weight_range")),
        sa.CheckConstraint("min_score < max_score", name=op.f("ck_eval_criteria_score_range")),
        sa.ForeignKeyConstraint(
            ["set_id"],
            ["eval_criteria_sets.id"],
            name=op.f("fk_eval_criteria_set_id_eval_criteria_sets"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_eval_criteria")),
    )
    op.create_index("ix_eval_criteria_set", "eval_criteria", ["set_id", "sort_order"], unique=False)
    op.create_table(
        "eval_pillars",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("criterion_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["criterion_id"],
            ["eval_criteria.id"],
            name=op.f("fk_eval_pillars_criterion_id_eval_criteria"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_eval_pillars")),
    )
    op.create_index("ix_eval_pillars_criterion", "eval_pillars", ["criterion_id", "sort_order"], unique=False)
    op.create_table(
        "rfp_scorecards",
        sa.Column("rfp_id", sa.UUID(), nullable=False),
        sa.Column("set_id", sa.UUID(), nullable=False),
        sa.Column("scores", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total", sa.Numeric(5, 2), nullable=True),
        sa.Column("decision", sa.String(length=12), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("ai_model", sa.String(length=64), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("decision IN ('undecided', 'bid', 'no_bid')", name=op.f("ck_rfp_scorecards_decision_valid")),
        sa.ForeignKeyConstraint(
            ["rfp_id"], ["rfps.id"], name=op.f("fk_rfp_scorecards_rfp_id_rfps"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["set_id"],
            ["eval_criteria_sets.id"],
            name=op.f("fk_rfp_scorecards_set_id_eval_criteria_sets"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("rfp_id", name=op.f("pk_rfp_scorecards")),
    )


def downgrade() -> None:
    op.drop_table("rfp_scorecards")
    op.drop_index("ix_eval_pillars_criterion", table_name="eval_pillars")
    op.drop_table("eval_pillars")
    op.drop_index("ix_eval_criteria_set", table_name="eval_criteria")
    op.drop_table("eval_criteria")
    op.drop_index("uq_eval_criteria_sets_current", table_name="eval_criteria_sets")
    op.drop_table("eval_criteria_sets")
    op.drop_column("rfps", "outcome_price_position")
    op.drop_column("rfps", "outcome_competitor")
    op.drop_column("rfps", "outcome_reason_code")
