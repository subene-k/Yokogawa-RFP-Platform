"""Evidence links and compliance (Phase 6).

* ``SectionEvidence``: evidence for one requirement - a Content Library item or an uploaded file (datasheet,
  certificate). Links belong to the section, not to one answer version, so they survive re-drafting.
* ``ComplianceVocabulary``: the codes a compliance statement may use (Yokogawa house Table of Compliance per domain,
  or a customer's format). Every code maps to one internal canonical status, so statements can be exported in any
  vocabulary and statistics never depend on the customer's wording (BR-060).
* ``ComplianceRun`` / ``ComplianceVerdict``: AI assessment (advisory, Emplay statuses + risk + reason + fix). A
  verdict is *stale* when the section's current answer is no longer the one that was assessed.
* ``ComplianceRow``: the customer-facing statement per requirement (code, remark, cost/schedule impact), skip flag
  and the human verification state. The AI suggestion and the human decision are stored separately (BR-061); a
  verification only counts for the answer version that was verified.
* ``RfpCompliance``: the vocabulary an RFP uses for its statements.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from yrfp.core.db import Base, utcnow, uuid7

AI_STATUSES = (
    "fully_compliant",
    "partially_compliant",
    "non_compliant",
    "missing",
    "requires_manual_check",
    "not_applicable",
)
RISKS = ("high", "medium", "low")
CANONICAL_STATUSES = (
    "comply",
    "comply_with_clarification",
    "enhancement",
    "alternative",
    "deviation",
    "exception",
    "option",
    "not_applicable",
    "manual_check",
)
VERIFICATION_STATES = ("pending_verification", "verified", "rejected")
RUN_STATUSES = ("running", "done", "failed")
EVIDENCE_KINDS = ("library_item", "file")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


class SectionEvidence(Base):
    __tablename__ = "section_evidence"
    __table_args__ = (
        CheckConstraint(f"kind IN {_in(EVIDENCE_KINDS)}", name="kind_valid"),
        CheckConstraint(
            "(kind = 'library_item' AND library_item_id IS NOT NULL) OR (kind = 'file' AND storage_key IS NOT NULL)",
            name="target_present",
        ),
        Index("ix_section_evidence_section", "section_id"),
        Index("ix_section_evidence_rfp", "rfp_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), nullable=False
    )
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sections.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    library_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("library_items.id", ondelete="SET NULL")
    )
    filename: Mapped[str | None] = mapped_column(String(255))
    file_type: Mapped[str | None] = mapped_column(String(16))
    content_type: Mapped[str | None] = mapped_column(String(128))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))
    storage_key: Mapped[str | None] = mapped_column(String(512))
    scan_status: Mapped[str | None] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(String(500))
    added_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class ComplianceVocabulary(Base):
    __tablename__ = "compliance_vocabularies"
    __table_args__ = (
        Index("ix_compliance_vocabularies_tenant", "tenant_id"),
        Index(
            "uq_compliance_vocabularies_default",
            "tenant_id",
            "business_domain_id",
            unique=True,
            postgresql_where=text("is_default AND is_active"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    business_domain_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("business_domains.id", ondelete="RESTRICT")
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    # [{"code": "C", "label": "Comply", "canonical": "comply"}, ...] in display order
    codes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # seeded house vocabulary
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class RfpCompliance(Base):
    __tablename__ = "rfp_compliance"

    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), primary_key=True
    )
    vocabulary_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("compliance_vocabularies.id", ondelete="RESTRICT"), nullable=False
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ComplianceRun(Base):
    __tablename__ = "compliance_runs"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(RUN_STATUSES)}", name="status_valid"),
        Index("ix_compliance_runs_rfp", "rfp_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="running")
    scope: Mapped[str] = mapped_column(String(12), nullable=False, default="all")  # all | section
    section_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    done_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    failed_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    override_reason: Mapped[str | None] = mapped_column(String(500))  # full run started before every answer existed
    error: Mapped[str | None] = mapped_column(Text)
    started_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ComplianceVerdict(Base):
    __tablename__ = "compliance_verdicts"
    __table_args__ = (
        CheckConstraint(f"ai_status IN {_in(AI_STATUSES)}", name="ai_status_valid"),
        CheckConstraint(f"risk IN {_in(RISKS)}", name="risk_valid"),
        Index("ix_compliance_verdicts_section", "section_id", "assessed_at"),
        Index("ix_compliance_verdicts_rfp", "rfp_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), nullable=False
    )
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sections.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("compliance_runs.id", ondelete="SET NULL")
    )
    response_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the answer that was assessed
    ai_status: Mapped[str] = mapped_column(String(24), nullable=False)
    risk: Mapped[str] = mapped_column(String(8), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    suggested_fix: Mapped[str] = mapped_column(Text, nullable=False, default="")
    suggested_code: Mapped[str | None] = mapped_column(String(16))
    suggested_remark: Mapped[str | None] = mapped_column(Text)
    downgraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # code rule applied
    model: Mapped[str | None] = mapped_column(String(64))
    assessed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ComplianceRow(Base):
    __tablename__ = "compliance_rows"
    __table_args__ = (
        CheckConstraint(f"verification IN {_in(VERIFICATION_STATES)}", name="verification_valid"),
        Index("ix_compliance_rows_rfp", "rfp_id"),
    )

    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sections.id", ondelete="CASCADE"), primary_key=True
    )
    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), nullable=False
    )
    is_skipped: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    skipped_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    skipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    vocabulary_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("compliance_vocabularies.id", ondelete="RESTRICT")
    )
    code: Mapped[str | None] = mapped_column(String(16))
    remark: Mapped[str | None] = mapped_column(Text)
    impact: Mapped[str | None] = mapped_column(String(500))  # cost / schedule impact for deviation lists
    code_source: Mapped[str | None] = mapped_column(String(8))  # ai (accepted suggestion) | human
    set_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verification: Mapped[str] = mapped_column(String(24), nullable=False, default="pending_verification")
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_response_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    verification_comment: Mapped[str | None] = mapped_column(String(500))
