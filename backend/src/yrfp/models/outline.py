"""Phase 12: per-RFP proposal outline on a master proposal TOC, and images extracted from library proposals.

* ``ProposalOutline``: one per RFP. The structure itself is computed from the master catalogue (yrfp.outline.catalog)
  and the requirements' master codes; this row only stores what people decided on top of it: tender rules
  (deviations / assumptions allowed, separate commercial volume, buyer-prescribed structure), section overrides
  (include / exclude with a reason, owner, title, order), buyer chapters, the buyer cross-reference, role owners
  and the architecture choice for section 2.1.
* ``LibraryAsset``: an image found inside a library proposal (DOCX ``word/media``) with its caption, the heading it
  sits under and its OCR text, so a past architecture drawing can be reused (rule 5) and checked for other
  customers' names.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from yrfp.core.db import Base, utcnow, uuid7
from yrfp.models.tenancy import TimestampMixin


class ProposalOutline(TimestampMixin, Base):
    __tablename__ = "proposal_outlines"
    __table_args__ = (UniqueConstraint("rfp_id", name="uq_proposal_outlines_rfp"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    rfp_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfps.id", ondelete="CASCADE"), nullable=False
    )
    catalog_id: Mapped[str] = mapped_column(String(40), nullable=False)
    catalog_version: Mapped[int] = mapped_column(Integer, nullable=False)
    rules: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    sections: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)  # key -> override
    order: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)  # manual order of keys
    buyer_chapters: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    cross_refs: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)  # clause id -> key
    role_owners: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)  # role -> user id
    architecture: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class LibraryAsset(Base):
    __tablename__ = "library_assets"
    __table_args__ = (UniqueConstraint("library_item_id", "media_name", name="uq_library_assets_item_media"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    library_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("library_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    media_name: Mapped[str] = mapped_column(String(200), nullable=False)
    content_type: Mapped[str] = mapped_column(String(80), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    caption: Mapped[str | None] = mapped_column(Text)
    heading: Mapped[str | None] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="figure")  # architecture | figure
    ocr_text: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
