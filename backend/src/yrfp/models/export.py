"""Export templates and export versions (Phase 9).

* ``ExportTemplate`` — an uploaded Word master (DOCX) in one business domain or SHARED. Versions of the same template
  share ``family_id``; exactly one version per family is active. The manifest is the list of ``TemplateSection`` rows
  (one per top-level heading, with fill mode, guidance and requirement-type mapping), ``TemplatePlaceholder`` rows
  (token → data binding) and the boilerplate paragraphs to strip (JSON on the template).
* ``Export`` — one generated version for an RFP: a proposal rendered into a template (DOCX, optional PDF) or the
  RFP's own Excel questionnaire filled in place. It records the template hash, options, the readiness report, any
  override (reason + person) and a snapshot of the answers used.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from yrfp.core.db import Base, utcnow, uuid7
from yrfp.models.tenancy import TimestampMixin

TEMPLATE_STATUSES = ("needs_review", "ready", "failed", "unsupported")
ARCHETYPES = ("skeleton", "master")
FILL_MODES = ("synthesise", "keep", "placeholders_only", "responses")
GUIDANCE_SOURCES = ("title", "ai", "human")
EXPORT_KINDS = ("proposal", "questionnaire")
EXPORT_STATUSES = ("queued", "rendering", "ready", "failed")
PDF_STATUSES = ("none", "pending", "ready", "failed", "unavailable")

# Placeholder bindings: where the value comes from at export time.
BINDINGS: dict[str, str] = {
    "rfp.title": "RFP title",
    "rfp.customer": "Customer",
    "rfp.reference_number": "Customer RFQ / reference no.",
    "rfp.vertical": "Vertical / industry",
    "rfp.due_date": "Submission deadline",
    "rfp.owner": "RFP owner",
    "rfp.domain": "Business domain",
    "today": "Today's date",
    "actor.name": "Person generating the export",
    "export.version": "Export version number",
    "ask": "Asked when exporting",
    "constant": "Fixed text",
    "remove": "Remove the placeholder",
}


def _in(values: tuple[str, ...] | list[str]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


class ExportTemplate(TimestampMixin, Base):
    __tablename__ = "export_templates"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(TEMPLATE_STATUSES)}", name="status_valid"),
        CheckConstraint(f"archetype IN {_in(ARCHETYPES)}", name="archetype_valid"),
        Index("ix_export_templates_family", "family_id", "version_no"),
        Index(
            "uq_export_templates_default",
            "tenant_id",
            "business_domain_id",
            unique=True,
            postgresql_where=text("is_default AND archived_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    business_domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("business_domains.id", ondelete="RESTRICT"), nullable=False
    )
    is_shared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    family_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    proposal_type_codes: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), nullable=False, default=list, server_default=text("'{}'")
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="needs_review")
    analysis_error: Mapped[str | None] = mapped_column(Text)
    archetype: Mapped[str] = mapped_column(String(12), nullable=False, default="skeleton")
    styles: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    boilerplate: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    warnings: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    analysed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class TemplateSection(Base):
    __tablename__ = "template_sections"
    __table_args__ = (
        CheckConstraint(f"fill_mode IN {_in(FILL_MODES)}", name="fill_mode_valid"),
        CheckConstraint(f"guidance_source IN {_in(GUIDANCE_SOURCES)}", name="guidance_source_valid"),
        Index("ix_template_sections_template", "template_id", "ordinal"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("export_templates.id", ondelete="CASCADE"), nullable=False
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    heading_text: Mapped[str] = mapped_column(String(500), nullable=False)
    heading_level: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    style_name: Mapped[str | None] = mapped_column(String(120))
    body_chars: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    subheadings: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    guidance: Mapped[str] = mapped_column(Text, nullable=False, default="")
    guidance_source: Mapped[str] = mapped_column(String(8), nullable=False, default="title")
    fill_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="keep")
    is_optional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_excluded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    requirement_types: Mapped[list[str]] = mapped_column(
        ARRAY(String(16)), nullable=False, default=list, server_default=text("'{}'")
    )
    edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class TemplatePlaceholder(Base):
    __tablename__ = "template_placeholders"
    __table_args__ = (
        CheckConstraint(f"binding IN {_in(list(BINDINGS))}", name="binding_valid"),
        Index("uq_template_placeholders_token", "template_id", "token", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("export_templates.id", ondelete="CASCADE"), nullable=False
    )
    token: Mapped[str] = mapped_column(String(200), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    binding: Mapped[str] = mapped_column(String(24), nullable=False, default="ask")
    constant_value: Mapped[str | None] = mapped_column(Text)
    occurrences: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Export(Base):
    __tablename__ = "exports"
    __table_args__ = (
        CheckConstraint(f"kind IN {_in(EXPORT_KINDS)}", name="kind_valid"),
        CheckConstraint(f"status IN {_in(EXPORT_STATUSES)}", name="status_valid"),
        CheckConstraint(f"pdf_status IN {_in(PDF_STATUSES)}", name="pdf_status_valid"),
        Index("ix_exports_rfp", "rfp_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="proposal")
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("export_templates.id", ondelete="RESTRICT")
    )
    template_name: Mapped[str | None] = mapped_column(String(200))
    template_version_no: Mapped[int | None] = mapped_column(Integer)
    template_sha256: Mapped[str | None] = mapped_column(String(64))
    source_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfp_files.id", ondelete="RESTRICT")
    )
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="queued")
    pdf_status: Mapped[str] = mapped_column(String(12), nullable=False, default="none")
    options: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    values: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    validation: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    override_reason: Mapped[str | None] = mapped_column(Text)
    override_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    docx_key: Mapped[str | None] = mapped_column(String(300))
    pdf_key: Mapped[str | None] = mapped_column(String(300))
    xlsx_key: Mapped[str | None] = mapped_column(String(300))
    output_sha256: Mapped[str | None] = mapped_column(String(64))
    stats: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    published_item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
