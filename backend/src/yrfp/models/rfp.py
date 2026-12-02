"""RFPs, their team members and their files (Emplay: RFPs list, RFP header, Assets tab)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from yrfp.core.db import Base, utcnow, uuid7
from yrfp.models.tenancy import TimestampMixin

RFP_STATUSES = ("new", "extracting", "extracted", "drafting", "in_progress", "in_review", "approved", "submitted")
RFP_OUTCOMES = ("won", "lost", "no_decision")
TENDER_TYPES = ("RFP", "RFQ", "RFI", "Tender", "EOI", "Budgetary", "Other")
MEMBER_ROLES = ("owner", "contributor", "reviewer")
FILE_ROLES = ("main", "tender_file", "knowledge_base", "reference_only")
SCAN_STATUSES = ("pending", "clean", "infected", "failed", "skipped")
PARSE_STATUSES = ("pending", "processing", "parsed", "failed", "unsupported")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


class Rfp(TimestampMixin, Base):
    __tablename__ = "rfps"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(RFP_STATUSES)}", name="status_valid"),
        CheckConstraint(f"outcome IS NULL OR outcome IN {_in(RFP_OUTCOMES)}", name="outcome_valid"),
        CheckConstraint(f"tender_type IS NULL OR tender_type IN {_in(TENDER_TYPES)}", name="tender_type_valid"),
        Index("ix_rfps_scope", "tenant_id", "business_domain_id", "status", "due_at"),
        Index("ix_rfps_updated", "tenant_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    business_domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("business_domains.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    customer: Mapped[str | None] = mapped_column(String(300))
    vertical: Mapped[str | None] = mapped_column(String(120))
    reference_number: Mapped[str | None] = mapped_column(String(120))
    tender_type: Mapped[str | None] = mapped_column(String(32))
    brief: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="new")
    outcome: Mapped[str | None] = mapped_column(String(16))
    outcome_reason: Mapped[str | None] = mapped_column(Text)
    outcome_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Phase 10 (M15): structured outcome details for win-loss analysis.
    outcome_reason_code: Mapped[str | None] = mapped_column(String(40))
    outcome_competitor: Mapped[str | None] = mapped_column(String(200))
    outcome_price_position: Mapped[str | None] = mapped_column(String(16))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class RfpMember(Base):
    """RFP team: the owner plus contributors and reviewers (section-level roles arrive with requirements)."""

    __tablename__ = "rfp_members"
    __table_args__ = (
        CheckConstraint(f"role IN {_in(MEMBER_ROLES)}", name="role_valid"),
        # Exactly one owner per RFP.
        Index("uq_rfp_members_one_owner", "rfp_id", unique=True, postgresql_where=text("role = 'owner'")),
    )

    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    added_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class RfpFile(Base):
    """A tender document belonging to an RFP. Exactly one active file has role 'main' (locked)."""

    __tablename__ = "rfp_files"
    __table_args__ = (
        CheckConstraint(f"role IN {_in(FILE_ROLES)}", name="role_valid"),
        CheckConstraint(f"scan_status IN {_in(SCAN_STATUSES)}", name="scan_status_valid"),
        CheckConstraint(f"parse_status IN {_in(PARSE_STATUSES)}", name="parse_status_valid"),
        Index(
            "uq_rfp_files_one_main",
            "rfp_id",
            unique=True,
            postgresql_where=text("role = 'main' AND removed_at IS NULL"),
        ),
        Index("ix_rfp_files_rfp", "rfp_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(16), nullable=False)  # detected type: pdf, docx, xlsx...
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)
    scan_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    include_in_extraction: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    note: Mapped[str | None] = mapped_column(Text)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    superseded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    uploaded_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    # --- Phase 3: document processing -------------------------------------------------------------------
    # Files unpacked from a ZIP / e-mail point at the archive or message they came from.
    parent_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfp_files.id", ondelete="CASCADE"), index=True
    )
    parse_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default=text("'pending'")
    )
    parse_error: Mapped[str | None] = mapped_column(Text)
    parsed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    page_count: Mapped[int | None] = mapped_column(Integer)
    text_chars: Mapped[int | None] = mapped_column(Integer)
    ocr_pages: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    # e.g. {"hiddenSheets": [...], "pagesWithoutText": [...], "unpacked": 3, "skippedMembers": [...]}
    flags: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    # Emplay "explainer": AI-drafted one-paragraph description, confirmed or edited by a person.
    explainer: Mapped[str | None] = mapped_column(Text)
    explainer_source: Mapped[str | None] = mapped_column(String(8))
    explainer_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    explainer_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class ProposalType(TimestampMixin, Base):
    """Kind of proposal (report) an RFP needs, e.g. DES-Blending, DES-TMS, RSBM. Each belongs to one domain.

    The selected types decide which domain knowledge, templates and AI context apply to an RFP. An RFP may have
    several types, also across domains (a joint tender); it is then visible to users of any of those domains.
    """

    __tablename__ = "proposal_types"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_proposal_types_tenant_code"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("business_domains.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # Domain context given to the AI for RFPs of this type (scope, products, typical requirements).
    ai_context: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class RfpProposalType(Base):
    __tablename__ = "rfp_proposal_types"

    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), primary_key=True
    )
    proposal_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proposal_types.id", ondelete="RESTRICT"), primary_key=True, index=True
    )
    added_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
