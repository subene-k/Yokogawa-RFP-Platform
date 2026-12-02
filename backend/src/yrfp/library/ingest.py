"""Library indexing (worker): parse → pages → chunks → embeddings (bge-m3 via the gateway) → AI tags (light tier).

Parsing reuses the Phase 3 parsers (PDF, Word, Excel visible sheets, PowerPoint, text; legacy Office via LibreOffice;
OCR for scanned pages), plus e-mail bodies (.msg / .eml), saved web pages (.html) and images (OCR). Chunks are
structure-aware: paragraphs are kept together up to ~3,500 characters with a ~400-character overlap, and each chunk
keeps its page range and heading.
"""

from __future__ import annotations

import io
import re
import uuid
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any

import structlog
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from yrfp.ai.client import AiClient, AiDocument, AiError, AiRequest, AiUnavailable, EmbedRequest
from yrfp.audit import service as audit
from yrfp.core.config import Settings
from yrfp.core.db import utcnow
from yrfp.files.storage import Storage
from yrfp.ingestion import parsers, tools
from yrfp.ingestion.unpack import UnpackError, unpack_eml, unpack_msg
from yrfp.models import (
    BusinessDomain,
    LibraryChunk,
    LibraryItem,
    LibraryItemProposalType,
    LibraryItemTag,
    LibraryPage,
    ProposalType,
    TagDimension,
    TagValue,
)

log = structlog.get_logger(__name__)

CHUNK_CHARS = 3_500
OVERLAP_CHARS = 400
LEGACY = {"doc": "docx", "xls": "xlsx", "ppt": "pptx"}


class _HtmlText(HTMLParser):
    """Visible text of a saved web page (scripts, styles and markup dropped)."""

    BLOCK = frozenset({"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in ("script", "style", "noscript", "template"):
            self._skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript", "template") and self._skip:
            self._skip -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_text(raw: bytes) -> str:
    p = _HtmlText()
    p.feed(parsers.decode_text(raw))
    p.close()
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", "".join(p.parts))).strip()


def _text_result(text: str, settings: Settings) -> parsers.ParseResult:
    return parsers.parse_text(io.BytesIO(text.encode("utf-8")), settings.text_page_chars)


@dataclass
class Chunk:
    text: str
    page_from: int
    page_to: int
    heading: str | None


def parse_item(storage: Storage, settings: Settings, item: LibraryItem) -> parsers.ParseResult:
    if item.kind == "answer" or not item.storage_key:
        result = parsers.ParseResult()
        result.pages = [parsers.Page(item.body_text or "", "Answer")]
        return result
    with storage.open(item.storage_key) as fh:
        stream = io.BytesIO(fh.read())
    ftype = item.file_type or ""
    if ftype in LEGACY:
        if not tools.tool_available(settings.soffice_cmd):
            raise parsers.ParseError("Legacy Office format: the document converter is not installed on this server.")
        try:
            stream = io.BytesIO(tools.convert_legacy(stream.getvalue(), ftype, LEGACY[ftype], settings))
        except (RuntimeError, OSError) as exc:
            raise parsers.ParseError("The legacy Office document could not be converted.") from exc
        ftype = LEGACY[ftype]
    if ftype == "pdf":
        result = parsers.parse_pdf(stream, settings.max_pages_per_file)
        if result.image_pages and settings.ocr_enabled and tools.tool_available(settings.tesseract_cmd):
            for page_no in result.image_pages:
                try:
                    txt = parsers._clean(tools.ocr_png(parsers.render_pdf_page_png(stream, page_no), settings))
                except (RuntimeError, OSError):
                    continue
                if txt:
                    result.pages[page_no - 1] = parsers.Page(txt, result.pages[page_no - 1].label, source="ocr")
                    item.ocr_pages += 1
        return result
    if ftype == "docx":
        return parsers.parse_docx(stream, settings.text_page_chars)
    if ftype == "xlsx":
        return parsers.parse_xlsx(stream)
    if ftype == "pptx":
        return parsers.parse_pptx(stream)
    if ftype in ("txt", "md", "csv"):
        return parsers.parse_text(stream, settings.text_page_chars)
    if ftype in ("msg", "eml"):
        try:
            body = (unpack_msg(stream) if ftype == "msg" else unpack_eml(stream)).body_text or ""
        except (UnpackError, ValueError) as exc:
            raise parsers.ParseError("The e-mail could not be read.") from exc
        return _text_result(body, settings)
    if ftype == "html":
        return _text_result(html_text(stream.getvalue()), settings)
    if ftype in ("jpg", "png", "tif"):
        if not (settings.ocr_enabled and tools.tool_available(settings.tesseract_cmd)):
            raise parsers.ParseError("Images are read with OCR, which is not available on this server.")
        try:
            txt = parsers._clean(tools.ocr_png(stream.getvalue(), settings))
        except (RuntimeError, OSError) as exc:
            raise parsers.ParseError("The image could not be read with OCR.") from exc
        item.ocr_pages = 1
        result = parsers.ParseResult()
        result.pages = [parsers.Page(txt, "Image", source="ocr")]
        return result
    raise parsers.ParseError(f"Files of type .{ftype} cannot be added to the library.")


def chunk_pages(pages: list[tuple[int, str | None, str]]) -> list[Chunk]:
    """Group paragraphs into ~3,500-character chunks with overlap; each chunk keeps its page range and heading."""
    chunks: list[Chunk] = []
    buf: list[str] = []
    size = 0
    start_page = 0
    heading: str | None = None
    last_page = 0
    for page_no, label, page_text in pages:
        for para in [p.strip() for p in page_text.split("\n\n") if p.strip()]:
            if not buf:
                start_page, heading = page_no, label
            if size + len(para) > CHUNK_CHARS and buf:
                body = "\n\n".join(buf)
                chunks.append(Chunk(body, start_page, last_page, heading))
                tail = body[-OVERLAP_CHARS:]
                buf, size = [tail], len(tail)
                start_page, heading = last_page, label
            while len(para) > CHUNK_CHARS:  # one very long paragraph (e.g. a table) is split hard
                chunks.append(Chunk(para[:CHUNK_CHARS], page_no, page_no, label))
                para = para[CHUNK_CHARS - OVERLAP_CHARS :]
            buf.append(para)
            size += len(para)
            last_page = page_no
    if buf and any(b.strip() for b in buf):
        chunks.append(Chunk("\n\n".join(buf), start_page, last_page, heading))
    return chunks


def vocabulary(db: Session, tenant_id: uuid.UUID, domain_id: uuid.UUID) -> dict[str, dict[str, uuid.UUID]]:
    """{dimension key: {value: tag_value_id}} for the item's domain plus values for every domain."""
    rows = db.execute(
        select(TagDimension.key, TagValue.value, TagValue.id)
        .join(TagValue, TagValue.dimension_id == TagDimension.id)
        .where(
            TagDimension.tenant_id == tenant_id,
            TagDimension.is_active.is_(True),
            TagValue.is_active.is_(True),
            (TagValue.business_domain_id.is_(None)) | (TagValue.business_domain_id == domain_id),
        )
        .order_by(TagDimension.sort_order, TagValue.sort_order)
    ).all()
    vocab: dict[str, dict[str, uuid.UUID]] = {}
    for key, value, vid in rows:
        vocab.setdefault(key, {})[value] = vid
    return vocab


def tag_schema(vocab: dict[str, dict[str, uuid.UUID]], type_codes: list[str]) -> dict[str, Any]:
    """Small schema (D-038): one enum per dimension (with "none"), plus the domain's proposal type codes."""
    props: dict[str, Any] = {key: {"type": "string", "enum": [*values, "none"]} for key, values in vocab.items()}
    props["proposalTypes"] = {"type": "array", "items": {"type": "string", "enum": type_codes or ["none"]}}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def auto_tag(db: Session, ai: AiClient, item: LibraryItem, user_id: uuid.UUID | None, mode: str = "ai") -> int:
    """AI picks one value per dimension from the vocabulary only (anything else is discarded) and suggests proposal
    types of the item's domain. Human tags are never replaced. Returns the number of tags added."""
    vocab = vocabulary(db, item.tenant_id, item.business_domain_id)
    types = list(
        db.execute(
            select(ProposalType).where(
                ProposalType.tenant_id == item.tenant_id,
                ProposalType.business_domain_id == item.business_domain_id,
                ProposalType.is_active.is_(True),
            )
        ).scalars()
    )
    sample = "\n\n".join(
        p.text
        for p in db.execute(
            select(LibraryPage).where(LibraryPage.item_id == item.id).order_by(LibraryPage.page_no).limit(6)
        ).scalars()
    )[:12_000]
    if not sample.strip() or not vocab:
        return 0
    if mode == "keyword":
        data = keyword_tags(f"{item.name}\n{sample}", vocab, types)
        return _apply_tags(db, item, vocab, types, data)
    domain = db.get(BusinessDomain, item.business_domain_id)
    type_lines = "; ".join(f"{t.code} = {t.name}: {t.description or ''}" for t in types)
    result = ai.complete(
        db,
        AiRequest(
            skill="auto-tag",
            tier="light",
            system="You classify documents for a bid content library. Use only the listed values.",
            instruction=(
                f'Classify the library document "{item.name}". For each dimension pick exactly one listed value, '
                'or "none" if none fits. proposalTypes: the proposal types this content is specific to '
                f"(empty if it applies to all). Proposal types: {type_lines or 'none'}."
            ),
            documents=[AiDocument(label="D1", title=item.name, text=sample[:4000])],  # D-090: small sample
            json_schema=tag_schema(vocab, [t.code for t in types]),
            max_tokens=2000,
            tenant_id=item.tenant_id,
            user_id=user_id,
            business_domain_id=item.business_domain_id,
            business_domain_code=domain.code if domain else None,
        ),
    )
    return _apply_tags(db, item, vocab, types, result.data or {})


def keyword_tags(text: str, vocab: dict[str, dict[str, uuid.UUID]], types: list[ProposalType]) -> dict[str, Any]:
    """Deterministic tagging (D-095): per dimension the vocabulary value named most often in the text (whole words),
    else "none"; proposal types whose distinctive name words appear. Free and instant, for bulk library loads."""
    low = text.lower()

    def count(term: str) -> int:
        return len(re.findall(rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])", low))

    data: dict[str, Any] = {}
    for key, values in vocab.items():
        scored = sorted(((count(v), v) for v in values if v.lower() != "none"), reverse=True)
        data[key] = scored[0][1] if scored and scored[0][0] > 0 else "none"
    picked = []
    for t in types:
        words = [w for w in re.findall(r"[A-Za-z]{3,}", f"{t.name} {t.code}") if w.upper() not in ("DES", "RSBM")]
        if words and any(count(w) >= 2 for w in words):
            picked.append(t.code)
    data["proposalTypes"] = picked
    return data


def _apply_tags(
    db: Session,
    item: LibraryItem,
    vocab: dict[str, dict[str, uuid.UUID]],
    types: list[ProposalType],
    data: dict[str, Any],
) -> int:
    human = set(
        db.execute(
            select(TagDimension.key)
            .join(TagValue, TagValue.dimension_id == TagDimension.id)
            .join(LibraryItemTag, LibraryItemTag.tag_value_id == TagValue.id)
            .where(LibraryItemTag.item_id == item.id, LibraryItemTag.source == "human")
        ).scalars()
    )
    db.execute(delete(LibraryItemTag).where(LibraryItemTag.item_id == item.id, LibraryItemTag.source == "ai"))
    added = 0
    for key, values in vocab.items():
        picked = data.get(key)
        if key in human or not isinstance(picked, str) or picked not in values:
            continue  # outside the vocabulary (or "none"): discarded
        db.add(LibraryItemTag(item_id=item.id, tag_value_id=values[picked], source="ai"))
        added += 1
    has_types = db.execute(select(LibraryItemProposalType).where(LibraryItemProposalType.item_id == item.id)).first()
    if not has_types:
        by_code = {t.code: t.id for t in types}
        for code in data.get("proposalTypes") or []:
            if isinstance(code, str) and code in by_code:
                db.add(LibraryItemProposalType(item_id=item.id, proposal_type_id=by_code[code], source="ai"))
    db.flush()
    return added


def index_item(
    db: Session,
    storage: Storage,
    settings: Settings,
    ai: AiClient,
    item_id: uuid.UUID,
    user_id: uuid.UUID | None,
    *,
    retag: bool = True,
) -> LibraryItem:
    item = db.get(LibraryItem, item_id)
    if item is None:
        raise ValueError("Library item not found")
    item.index_status, item.index_error = "processing", None
    db.commit()
    try:
        result = parse_item(storage, settings, item)
    except parsers.ParseError as exc:
        item.index_status, item.index_error = "failed", str(exc)
        db.commit()
        return item
    db.execute(delete(LibraryChunk).where(LibraryChunk.item_id == item.id))
    db.execute(delete(LibraryPage).where(LibraryPage.item_id == item.id))
    pages: list[tuple[int, str | None, str]] = []
    for n, p in enumerate(result.pages, start=1):
        # Headings can be long (e.g. a whole Vietnamese spec title): the label column holds 200 characters.
        label = (p.label or None) and p.label[:200]
        db.add(LibraryPage(item_id=item.id, page_no=n, label=label, text=p.text, source=p.source))
        if p.text.strip():
            pages.append((n, p.label, p.text))
    item.page_count = len(result.pages)
    chunks = chunk_pages(pages)
    if not chunks:
        item.index_status, item.index_error = "failed", "No text could be read from this file."
        db.commit()
        return item
    domain = db.get(BusinessDomain, item.business_domain_id)
    try:
        emb = ai.embed(
            db,
            EmbedRequest(
                texts=[f"{c.heading or ''}\n{c.text}".strip() for c in chunks],
                tenant_id=item.tenant_id,
                user_id=user_id,
                business_domain_id=item.business_domain_id,
                business_domain_code=domain.code if domain else None,
            ),
        )
    except (AiError, AiUnavailable) as exc:
        db.rollback()
        item = db.get(LibraryItem, item_id) or item
        item.index_status = "failed"
        item.index_error = getattr(exc, "detail", None) or str(exc) or "Embedding failed."
        db.commit()
        return item
    for i, (c, vec) in enumerate(zip(chunks, emb.vectors, strict=True)):
        db.add(
            LibraryChunk(
                item_id=item.id,
                business_domain_id=item.business_domain_id,
                is_shared=item.is_shared,
                ordinal=i,
                page_from=c.page_from,
                page_to=c.page_to,
                heading=(c.heading or None) and c.heading[:300],
                text=c.text,
                embedding=vec,
            )
        )
    item.chunk_count = len(chunks)
    item.embedding_model = emb.model
    item.index_status, item.indexed_at = "indexed", utcnow()
    db.flush()
    if retag:
        try:
            auto_tag(db, ai, item, user_id, settings.library_autotag)
        except (AiError, AiUnavailable) as exc:
            log.warning("auto_tag_failed", item=str(item.id), code=getattr(exc, "code", "unavailable"))
    audit.record(
        db,
        tenant_id=item.tenant_id,
        actor_id=user_id,
        action="library.indexed",
        entity_type="library_item",
        entity_id=item.id,
        business_domain_id=item.business_domain_id,
        after={"pages": item.page_count, "chunks": item.chunk_count, "model": emb.model},
    )
    db.commit()
    return item
