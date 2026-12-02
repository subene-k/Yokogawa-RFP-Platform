"""RFP evaluation criteria and bid-fit scorecards (Phase 10, M17).

* ``EvalCriteriaSet`` — one version of a business domain's criteria (Emplay "Evaluation Configuration"). Saving
  creates a new version; exactly one version per domain is current. Criteria weights total 100 %.
* ``EvalCriterion`` / ``EvalPillar`` — criteria with weight and allowed score range, and their pillars.
* ``RfpScorecard`` — the bid / no-bid self-assessment of one RFP against a criteria version (kept when the criteria
  change later): a score and rationale per pillar, AI-suggested or entered, and the weighted total.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from yrfp.core.db import Base, utcnow, uuid7

DECISIONS = ("undecided", "bid", "no_bid")
OUTCOME_REASON_CODES = (
    "price",
    "technical_fit",
    "compliance_gap",
    "delivery_time",
    "references_experience",
    "relationship_incumbent",
    "local_content",
    "scope_cancelled",
    "other",
)
PRICE_POSITIONS = ("lower", "similar", "higher", "unknown")


class EvalCriteriaSet(Base):
    __tablename__ = "eval_criteria_sets"
    __table_args__ = (
        Index(
            "uq_eval_criteria_sets_current",
            "tenant_id",
            "business_domain_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    business_domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("business_domains.id", ondelete="RESTRICT"), nullable=False
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    is_current: Mapped[bool] = mapped_column(nullable=False, default=True)
    note: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class EvalCriterion(Base):
    __tablename__ = "eval_criteria"
    __table_args__ = (
        CheckConstraint("weight >= 0 AND weight <= 100", name="weight_range"),
        CheckConstraint("min_score < max_score", name="score_range"),
        Index("ix_eval_criteria_set", "set_id", "sort_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    set_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("eval_criteria_sets.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    weight: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    min_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_score: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    color: Mapped[str] = mapped_column(String(7), nullable=False, default="#00BCEB")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class EvalPillar(Base):
    __tablename__ = "eval_pillars"
    __table_args__ = (Index("ix_eval_pillars_criterion", "criterion_id", "sort_order"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    criterion_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("eval_criteria.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class RfpScorecard(Base):
    __tablename__ = "rfp_scorecards"
    __table_args__ = (CheckConstraint(f"decision IN {DECISIONS!r}", name="decision_valid"),)

    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), primary_key=True
    )
    set_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("eval_criteria_sets.id", ondelete="RESTRICT"), nullable=False
    )
    scores: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    total: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    decision: Mapped[str] = mapped_column(String(12), nullable=False, default="undecided")
    notes: Mapped[str | None] = mapped_column(Text)
    ai_model: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
