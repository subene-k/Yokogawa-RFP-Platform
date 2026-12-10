"""Requirement tree, responses and review (Phase 4; Emplay Requirements tab and section detail page).

* ``Section``: one node of an RFP's requirement tree. Groups hold children; leaves carry the requirement text,
  its role (requirement / informational / instruction / evaluation criteria), required level, response format
  and category. ``extraction_key`` makes re-extraction an upsert, so it never duplicates sections.
* ``SectionAssignee``: Owner / Contributor / Reviewer per section (one owner).
* ``SectionResponse``: manual answer versions; exactly one is current.
* ``SectionComment``, ``ReviewAction`` (append-only), ``ExtractionRun`` (status per RFP), ``ExtractionSnapshot``
  (what a re-extraction added, changed and removed, for restore) and ``ExtractionFinding`` (completeness check).

Every row records who created or changed it (D-037).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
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

NODE_KINDS = ("group", "leaf")
NODE_ROLES = ("requirement", "informational", "instruction", "evaluation_criteria")
REQUIRED_LEVELS = ("mandatory", "good_to_have")
RESPONSE_FORMATS = ("prose", "yesno", "grid", "numeric", "upload", "review")
SECTION_TYPES = (
    "scope",
    "technical",
    "compliance",
    "commercial",
    "legal",
    "security",
    "quality",
    "safety",
    "delivery",
    "training",
    "support",
    "admin",
    "submission",
    "timeline",
    "pricing",
    "evidence",
    "other",
)
SECTION_STATUSES = (
    "pending",
    "queued",
    "generating",
    "drafted",
    "submitted",
    "changes_requested",
    "approved",
    "acknowledged",
    "confirmed",
    "failed",
)
SECTION_SOURCES = ("extracted", "manual")
ASSIGNEE_ROLES = ("owner", "contributor", "reviewer")
RESPONSE_ORIGINS = ("human", "ai_draft", "ai_refine", "library_seed")
REVIEW_ACTIONS = ("submit", "approve", "request_changes", "confirm", "reopen")
EXTRACTION_STATUSES = ("pending", "running", "ready", "failed")
FINDING_STATUSES = ("open", "dismissed", "added")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


class Section(TimestampMixin, Base):
    __tablename__ = "sections"
    __table_args__ = (
        CheckConstraint(f"node_kind IN {_in(NODE_KINDS)}", name="node_kind_valid"),
        CheckConstraint(f"node_role IN {_in(NODE_ROLES)}", name="node_role_valid"),
        CheckConstraint(
            f"required_level IS NULL OR required_level IN {_in(REQUIRED_LEVELS)}", name="required_level_valid"
        ),
        CheckConstraint(f"response_format IN {_in(RESPONSE_FORMATS)}", name="response_format_valid"),
        CheckConstraint(f"section_type IN {_in(SECTION_TYPES)}", name="section_type_valid"),
        CheckConstraint(f"status IS NULL OR status IN {_in(SECTION_STATUSES)}", name="status_valid"),
        CheckConstraint(f"source IN {_in(SECTION_SOURCES)}", name="source_valid"),
        UniqueConstraint("rfp_id", "extraction_key", name="uq_sections_rfp_extraction_key"),
        Index("ix_sections_tree", "rfp_id", "parent_id", "ordinal"),
        Index("ix_sections_status", "rfp_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), nullable=False
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sections.id", ondelete="SET NULL"), index=True
    )
    path: Mapped[str] = mapped_column(String(64), nullable=False)  # display badge, e.g. "5.2.1" or "App1.2"
    number: Mapped[str | None] = mapped_column(String(64))  # clause number as written in the tender
    depth: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    node_kind: Mapped[str] = mapped_column(String(8), nullable=False, default="leaf")
    node_role: Mapped[str] = mapped_column(String(24), nullable=False, default="requirement")
    node_role_overridden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    requirement_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    required_level: Mapped[str | None] = mapped_column(String(16))
    response_format: Mapped[str] = mapped_column(String(16), nullable=False, default="prose")
    section_type: Mapped[str] = mapped_column(String(16), nullable=False, default="other")
    section_type_overridden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str | None] = mapped_column(String(20))
    needs_reapproval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    confidence: Mapped[int | None] = mapped_column(Integer)
    target_date: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(10), nullable=False, default="extracted")
    source_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfp_files.id", ondelete="SET NULL")
    )
    source_page_from: Mapped[int | None] = mapped_column(Integer)
    source_page_to: Mapped[int | None] = mapped_column(Integer)
    citations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    extraction_key: Mapped[str | None] = mapped_column(String(64))
    # Clause identity independent of wording (number, or parent + heading): matches amended clauses on re-extract.
    extraction_anchor: Mapped[str | None] = mapped_column(String(400))
    # Set by re-extraction when the clause text changed (amendment); cleared when someone edits the section.
    changed_by_extraction_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    previous_text: Mapped[str | None] = mapped_column(Text)
    draft_error: Mapped[str | None] = mapped_column(Text)  # Phase 5: last AI drafting failure, shown on the section
    # Phase 6: None = automatic (upload-format or evidence-type requirements need evidence); True/False = set by a user
    evidence_required: Mapped[bool | None] = mapped_column(Boolean)
    # Phase 12: master section code of the proposal catalogue (e.g. "D3", "A6.3"; "U1" = unmapped, held for review)
    master_code: Mapped[str | None] = mapped_column(String(12))
    master_code_source: Mapped[str | None] = mapped_column(String(8))  # ai | human
    master_code_reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class SectionAssignee(Base):
    __tablename__ = "section_assignees"
    __table_args__ = (
        CheckConstraint(f"role IN {_in(ASSIGNEE_ROLES)}", name="role_valid"),
        Index("uq_section_assignees_one_owner", "section_id", unique=True, postgresql_where=text("role = 'owner'")),
    )

    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sections.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(16), primary_key=True)
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SectionResponse(Base):
    """One version of the answer to a section. Versions are never edited; a change creates a new version."""

    __tablename__ = "responses"
    __table_args__ = (
        CheckConstraint(f"origin IN {_in(RESPONSE_ORIGINS)}", name="origin_valid"),
        UniqueConstraint("section_id", "version_no", name="uq_responses_section_version"),
        Index("uq_responses_one_current", "section_id", unique=True, postgresql_where=text("is_current")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sections.id", ondelete="CASCADE"), nullable=False
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_response_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    origin: Mapped[str] = mapped_column(String(16), nullable=False, default="human")
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    # --- Phase 5: AI drafting (all nullable / defaulted; human answers leave them empty) -----------------------
    gaps: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    # Paragraph numbers (0-based) that cite no supplied passage: "No sources - verify before approving".
    unsupported: Mapped[list[int]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    confidence: Mapped[int | None] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(String(64))
    refine_instruction: Mapped[str | None] = mapped_column(Text)
    guideline_version: Mapped[int | None] = mapped_column(Integer)
    dropped_citations: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    seed_item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # library_seed answers


class SectionComment(Base):
    __tablename__ = "section_comments"
    __table_args__ = (Index("ix_section_comments_section", "section_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sections.id", ondelete="CASCADE"), nullable=False
    )
    response_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("responses.id", ondelete="SET NULL")
    )
    parent_comment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("section_comments.id", ondelete="CASCADE")
    )
    author_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ReviewAction(Base):
    """Immutable review history (submit, approve, request changes, confirm). Append-only via trigger."""

    __tablename__ = "review_actions"
    __table_args__ = (
        CheckConstraint(f"action IN {_in(REVIEW_ACTIONS)}", name="action_valid"),
        Index("ix_review_actions_section", "section_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sections.id", ondelete="CASCADE"), nullable=False
    )
    response_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ExtractionRun(Base):
    """Latest requirement extraction for an RFP (one row per RFP, like the summary)."""

    __tablename__ = "rfp_extractions"
    __table_args__ = (CheckConstraint(f"status IN {_in(EXTRACTION_STATUSES)}", name="status_valid"),)

    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(64))
    provider: Mapped[str | None] = mapped_column(String(16))
    # {"added", "changed", "unchanged", "removed", "chunks", "droppedCitations", "findings", "files"}
    stats: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    file_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    requested_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    runs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ExtractionSnapshot(Base):
    """What one re-extraction changed, so removed sections (with their answers) can be restored."""

    __tablename__ = "extraction_snapshots"
    __table_args__ = (Index("ix_extraction_snapshots_rfp", "rfp_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), nullable=False
    )
    # {"added": [...], "changed": [...], "removed": [{id, path, name, responses, manualChildren}]}
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    restored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    restored_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dismissed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class ExtractionFinding(Base):
    """Completeness check: a shall/must/required sentence not covered by any extracted requirement."""

    __tablename__ = "extraction_findings"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(FINDING_STATUSES)}", name="status_valid"),
        Index("ix_extraction_findings_rfp", "rfp_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="possibly_missed_sentence")
    file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfp_files.id", ondelete="CASCADE")
    )
    page_no: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    section_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


__all__ = [
    "ASSIGNEE_ROLES",
    "NODE_ROLES",
    "RESPONSE_FORMATS",
    "SECTION_TYPES",
    "ExtractionFinding",
    "ExtractionRun",
    "ExtractionSnapshot",
    "ReviewAction",
    "Section",
    "SectionAssignee",
    "SectionComment",
    "SectionResponse",
]
