"""Content Library, tag vocabulary, response guidelines and AI drafting records (Phase 5).

* ``LibraryItem``: an uploaded document or a published answer. Exactly one owning business domain (NOT NULL), and
  optionally SHARED with every domain (Admin only, with a reason, audited). Approval state ``draft`` → ``approved`` →
  ``outdated``: only approved, non-archived items are used as drafting sources. Versions form a chain.
* ``LibraryChunk``: searchable passage with its page range, a full-text vector and a 1024-dimensional embedding
  (bge-m3). The domain and SHARED flag are copied from the item so retrieval filters in SQL, never in Python.
* Tag vocabulary (dimensions and values, values per domain or for all) and item tags (AI or human).
* Response guidelines per RFP (≤ 2,000 characters, versioned) and per-domain defaults copied into new RFPs.
* Draft runs (bulk drafting with pause) and the citations of AI-drafted answers.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from yrfp.core.db import Base, utcnow, uuid7
from yrfp.models.tenancy import TimestampMixin

EMBED_DIM = 1024
ITEM_KINDS = ("document", "answer")
ITEM_SOURCES = ("upload", "folder", "rfp_publish")
INDEX_STATUSES = ("pending", "processing", "indexed", "failed")
APPROVAL_STATES = ("draft", "approved", "outdated")
TAG_SOURCES = ("ai", "human")
DRAFT_RUN_STATUSES = ("running", "paused", "done", "cancelled")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


class Vector(UserDefinedType[list[float]]):
    """pgvector column without an extra Python dependency: values travel as the text form '[x,y,...]'."""

    cache_ok = True

    def __init__(self, dim: int) -> None:
        self.dim = dim

    def get_col_spec(self, **_: Any) -> str:
        return f"vector({self.dim})"

    def bind_processor(self, dialect: Any) -> Any:
        def process(value: list[float] | None) -> str | None:
            return None if value is None else "[" + ",".join(f"{float(v):.7g}" for v in value) + "]"

        return process

    def result_processor(self, dialect: Any, coltype: Any) -> Any:
        def process(value: Any) -> list[float] | None:
            if value is None:
                return None
            if isinstance(value, str):
                return [float(x) for x in value.strip("[]").split(",") if x]
            return [float(x) for x in value]

        return process


def vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{float(v):.7g}" for v in values) + "]"


class LibraryItem(TimestampMixin, Base):
    __tablename__ = "library_items"
    __table_args__ = (
        CheckConstraint(f"kind IN {_in(ITEM_KINDS)}", name="kind_valid"),
        CheckConstraint(f"source IN {_in(ITEM_SOURCES)}", name="source_valid"),
        CheckConstraint(f"index_status IN {_in(INDEX_STATUSES)}", name="index_status_valid"),
        CheckConstraint(f"approval IN {_in(APPROVAL_STATES)}", name="approval_valid"),
        CheckConstraint("char_length(name) > 0", name="name_not_empty"),
        # The same file is not ingested twice in one domain (archived copies excepted).
        Index(
            "uq_library_items_domain_sha",
            "tenant_id",
            "business_domain_id",
            "sha256",
            unique=True,
            postgresql_where=text("archived_at IS NULL AND sha256 IS NOT NULL AND superseded_by_id IS NULL"),
        ),
        Index("ix_library_items_scope", "tenant_id", "business_domain_id", "approval"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    business_domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("business_domains.id", ondelete="RESTRICT"), nullable=False
    )
    is_shared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    shared_reason: Mapped[str | None] = mapped_column(Text)
    shared_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    shared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False, default="document")
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="upload")
    folder: Mapped[str | None] = mapped_column(String(500))
    filename: Mapped[str | None] = mapped_column(String(255))
    file_type: Mapped[str | None] = mapped_column(String(16))
    content_type: Mapped[str | None] = mapped_column(String(120))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))
    storage_key: Mapped[str | None] = mapped_column(String(300), unique=True)
    scan_status: Mapped[str | None] = mapped_column(String(16))
    body_text: Mapped[str | None] = mapped_column(Text)  # published answers
    notes: Mapped[str | None] = mapped_column(Text)
    index_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    index_error: Mapped[str | None] = mapped_column(Text)
    approval: Mapped[str] = mapped_column(String(12), nullable=False, default="draft")
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    root_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)  # first version of the chain
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    page_count: Mapped[int | None] = mapped_column(Integer)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ocr_pages: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    embedding_model: Mapped[str | None] = mapped_column(String(64))
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_rfp_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    source_section_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class LibraryItemProposalType(Base):
    """Items apply to one or more proposal types; items without a type apply to all of the domain (D-034)."""

    __tablename__ = "library_item_proposal_types"

    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("library_items.id", ondelete="CASCADE"), primary_key=True
    )
    proposal_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("proposal_types.id", ondelete="RESTRICT"), primary_key=True, index=True
    )
    source: Mapped[str] = mapped_column(String(8), nullable=False, default="human")


class LibraryPage(Base):
    __tablename__ = "library_pages"
    __table_args__ = (UniqueConstraint("item_id", "page_no", name="uq_library_pages_item_page"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("library_items.id", ondelete="CASCADE"), nullable=False
    )
    page_no: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str | None] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source: Mapped[str] = mapped_column(String(8), nullable=False, default="text")


class LibraryChunk(Base):
    __tablename__ = "library_chunks"
    __table_args__ = (
        Index("ix_library_chunks_item", "item_id", "ordinal"),
        Index("ix_library_chunks_domain", "business_domain_id", "is_shared"),
        Index("ix_library_chunks_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_library_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("library_items.id", ondelete="CASCADE"), nullable=False
    )
    business_domain_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    is_shared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    page_from: Mapped[int | None] = mapped_column(Integer)
    page_to: Mapped[int | None] = mapped_column(Integer)
    heading: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text, nullable=False)
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple', coalesce(heading, '') || ' ' || text)", persisted=True)
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBED_DIM))


class TagDimension(Base):
    __tablename__ = "tag_dimensions"
    __table_args__ = (UniqueConstraint("tenant_id", "key", name="uq_tag_dimensions_tenant_key"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    key: Mapped[str] = mapped_column(String(40), nullable=False)
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TagValue(Base):
    __tablename__ = "tag_values"
    __table_args__ = (UniqueConstraint("dimension_id", "business_domain_id", "value", name="uq_tag_values_value"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    dimension_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tag_dimensions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_domain_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # NULL = every domain
    value: Mapped[str] = mapped_column(String(120), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class LibraryItemTag(Base):
    __tablename__ = "library_item_tags"
    __table_args__ = (CheckConstraint(f"source IN {_in(TAG_SOURCES)}", name="source_valid"),)

    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("library_items.id", ondelete="CASCADE"), primary_key=True
    )
    tag_value_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tag_values.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    source: Mapped[str] = mapped_column(String(8), nullable=False, default="human")
    added_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class RfpGuideline(Base):
    """Response guidelines of one RFP (Emplay RFP Settings tab), injected into every draft and refine call."""

    __tablename__ = "rfp_guidelines"
    __table_args__ = (CheckConstraint("char_length(text) <= 2000", name="text_max_2000"),)

    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), primary_key=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="custom")  # domain_default | custom
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class DomainGuideline(Base):
    """Default response guidelines of a business domain; copied into new RFPs of that domain only."""

    __tablename__ = "domain_guidelines"
    __table_args__ = (CheckConstraint("char_length(text) <= 2000", name="text_max_2000"),)

    business_domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("business_domains.id", ondelete="CASCADE"), primary_key=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ResponseCitation(Base):
    """A library passage an AI-drafted answer cites (only passages that were supplied to the model)."""

    __tablename__ = "response_citations"
    __table_args__ = (Index("ix_response_citations_response", "response_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    response_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("responses.id", ondelete="CASCADE"), nullable=False
    )
    paragraph: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String(8), nullable=False)
    chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("library_chunks.id", ondelete="SET NULL")
    )
    item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    item_name: Mapped[str] = mapped_column(String(300), nullable=False)
    page_from: Mapped[int | None] = mapped_column(Integer)
    snippet: Mapped[str] = mapped_column(Text, nullable=False)


class DraftRun(Base):
    """Bulk drafting of pending sections ("Draft all pending"), pausable; per-section failures are isolated."""

    __tablename__ = "draft_runs"
    __table_args__ = (
        CheckConstraint(f"status IN {_in(DRAFT_RUN_STATUSES)}", name="status_valid"),
        Index("ix_draft_runs_rfp", "rfp_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="running")
    section_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    done_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    failed_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
