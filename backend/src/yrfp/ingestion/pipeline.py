"""Document processing pipeline: unpack -> convert -> parse -> OCR -> store pages -> AI explainer notes.

Runs in the worker. Idempotent: only files with ``parse_status='pending'`` are processed, and re-processing a
file replaces its pages. Children unpacked from archives and e-mails become ``rfp_files`` rows of their own
(validated and malware-scanned exactly like uploads) and are processed in the same run.
"""

from __future__ import annotations

import io
import uuid
from typing import Any

import structlog
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from yrfp.ai.client import AiClient, AiDocument, AiRequest, AiUnavailable, complete_many
from yrfp.ai.guard import has_enough_text
from yrfp.core.config import Settings
from yrfp.core.db import utcnow
from yrfp.files import scanner
from yrfp.files.storage import Storage, new_key
from yrfp.files.validation import UploadRejected, detect, safe_filename
from yrfp.ingestion import parsers, tools
from yrfp.ingestion.unpack import Member, UnpackError, unpack_eml, unpack_msg, unpack_zip
from yrfp.models import BusinessDomain, DocumentPage, Rfp, RfpFile

log = structlog.get_logger(__name__)

LEGACY = {"doc": "docx", "xls": "xlsx"}
CONTAINERS = {"zip", "eml", "msg"}


def _set(f: RfpFile, **flags: Any) -> None:
    f.flags = {**(f.flags or {}), **flags}


def _add_child(db: Session, storage: Storage, settings: Settings, parent: RfpFile, member: Member) -> RfpFile | None:
    depth = int((parent.flags or {}).get("depth", 0)) + 1
    name = safe_filename(member.name)
    skipped = list((parent.flags or {}).get("skippedMembers", []))
    try:
        if depth > settings.unpack_max_depth:
            raise UploadRejected("nested too deeply")
        if not member.data:
            raise UploadRejected("empty file")
        stream = io.BytesIO(member.data)
        kind = detect(name, stream)
        status, detail = scanner.scan(stream, settings)
        if status == "infected":
            raise UploadRejected(f"blocked by malware scanner ({detail})")
    except UploadRejected as exc:
        skipped.append({"name": name, "reason": str(exc)})
        _set(parent, skippedMembers=skipped)
        return None
    key = new_key(f"rfp/{parent.rfp_id}")
    storage.put(key, io.BytesIO(member.data))
    import hashlib

    child = RfpFile(
        rfp_id=parent.rfp_id,
        parent_file_id=parent.id,
        role="tender_file" if parent.role == "main" else parent.role,
        filename=name,
        file_type=kind.file_type,
        content_type=kind.content_type,
        size_bytes=len(member.data),
        sha256=hashlib.sha256(member.data).hexdigest(),
        storage_key=key,
        scan_status=status,
        include_in_extraction=parent.include_in_extraction,
        uploaded_by=parent.uploaded_by,
        parse_status="pending",
        flags={"depth": depth},
    )
    db.add(child)
    db.flush()
    return child


def _ocr_pages(f: RfpFile, stream: io.BytesIO, result: parsers.ParseResult, settings: Settings) -> None:
    if not result.image_pages:
        return
    if not (settings.ocr_enabled and tools.tool_available(settings.tesseract_cmd)):
        _set(f, ocrUnavailable=True)
        return
    done = 0
    for page_no in result.image_pages:
        try:
            text = parsers._clean(tools.ocr_png(parsers.render_pdf_page_png(stream, page_no), settings))
        except (RuntimeError, OSError):
            continue
        if text:
            result.pages[page_no - 1] = parsers.Page(text, result.pages[page_no - 1].label, source="ocr")
            done += 1
    f.ocr_pages = done


def _parse(db: Session, storage: Storage, settings: Settings, f: RfpFile) -> parsers.ParseResult:
    with storage.open(f.storage_key) as fh:
        stream = io.BytesIO(fh.read())
    ftype = f.file_type
    if ftype in LEGACY:
        if not tools.tool_available(settings.soffice_cmd):
            raise parsers.ParseError("Legacy Office format: the document converter is not installed on this server.")
        try:
            stream = io.BytesIO(tools.convert_legacy(stream.getvalue(), ftype, LEGACY[ftype], settings))
        except (RuntimeError, OSError) as exc:
            raise parsers.ParseError("The legacy Office document could not be converted.") from exc
        _set(f, convertedFrom=ftype)
        ftype = LEGACY[ftype]

    if ftype == "pdf":
        result = parsers.parse_pdf(stream, settings.max_pages_per_file)
        _ocr_pages(f, stream, result, settings)
        return result
    if ftype == "docx":
        return parsers.parse_docx(stream, settings.text_page_chars)
    if ftype == "xlsx":
        return parsers.parse_xlsx(stream)
    if ftype == "pptx":
        return parsers.parse_pptx(stream)
    if ftype in ("txt", "md", "csv"):
        return parsers.parse_text(stream, settings.text_page_chars)
    if ftype in CONTAINERS:
        try:
            unpacked = (
                unpack_zip(stream, settings)
                if ftype == "zip"
                else unpack_eml(stream)
                if ftype == "eml"
                else unpack_msg(stream)
            )
        except UnpackError as exc:
            raise parsers.ParseError(str(exc)) from exc
        created = [c for m in unpacked.members if (c := _add_child(db, storage, settings, f, m)) is not None]
        skipped = list((f.flags or {}).get("skippedMembers", [])) + unpacked.skipped
        _set(f, unpacked=len(created), skippedMembers=skipped)
        result = parsers.ParseResult()
        if unpacked.body_text:
            blocks = [(None, p) for p in unpacked.body_text.split("\n\n")]
            result.pages = parsers.chunk_blocks(blocks, settings.text_page_chars)
            for p in result.pages:
                p.label = p.label or "Message"
        return result
    raise parsers.ParseError(f"Files of type .{ftype} are not processed.")


def process_file(db: Session, storage: Storage, settings: Settings, f: RfpFile) -> None:
    f.parse_status = "processing"
    f.parse_error = None
    db.flush()
    if f.scan_status == "failed":
        # The scanner could not check the file at upload (busy or restarting): try again before giving up.
        with storage.open(f.storage_key) as fh:
            status, detail = scanner.scan(io.BytesIO(fh.read()), settings)
        f.scan_status = status
        if status == "failed":
            f.parse_status = "unsupported"
            f.parse_error = (
                f"The virus scanner could not check this file ({detail or 'no reply'}). "
                "Use “Process again” to retry; if it keeps failing, ask an administrator to check the scanner."
            )
            return
    if f.scan_status not in ("clean", "skipped"):
        f.parse_status = "unsupported"
        f.parse_error = "The malware scanner found a threat in this file. It is kept but never opened."
        return
    try:
        result = _parse(db, storage, settings, f)
    except parsers.ParseError as exc:
        f.parse_status = "unsupported" if "not installed" in str(exc) or "not processed" in str(exc) else "failed"
        f.parse_error = str(exc)
        return
    except Exception as exc:  # noqa: BLE001 - unexpected parser failure: record it on the file, keep going
        log.warning("parse_failed", file_id=str(f.id), error_type=type(exc).__name__)
        f.parse_status = "failed"
        f.parse_error = "The file could not be read."
        return

    db.execute(delete(DocumentPage).where(DocumentPage.file_id == f.id))
    total = 0
    for i, page in enumerate(result.pages, start=1):
        db.add(
            DocumentPage(
                file_id=f.id,
                rfp_id=f.rfp_id,
                page_no=i,
                label=(page.label or None) and page.label[:200],
                text=page.text,
                source=page.source,
                char_count=len(page.text),
            )
        )
        total += len(page.text)
    if result.flags:
        _set(f, **result.flags)
    f.page_count = len(result.pages)
    f.text_chars = total
    f.parsed_at = utcnow()
    f.parse_status = "parsed"
    if total == 0 and f.file_type not in CONTAINERS:
        _set(f, noText=True)


def process_pending(db: Session, storage: Storage, settings: Settings, rfp_id: uuid.UUID) -> dict[str, int]:
    """Process every pending file of an RFP (including children created along the way)."""
    processed = 0
    for _ in range(settings.unpack_max_members + 10):  # bounded loop: children are created at most this often
        pending = (
            db.execute(
                select(RfpFile)
                .where(RfpFile.rfp_id == rfp_id, RfpFile.parse_status == "pending", RfpFile.removed_at.is_(None))
                .order_by(RfpFile.created_at)
            )
            .scalars()
            .all()
        )
        if not pending:
            break
        for f in pending:
            process_file(db, storage, settings, f)
            db.commit()
            processed += 1
    return {"processed": processed}


EXPLAINER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"explainer": {"type": "string"}},
    "required": ["explainer"],
    "additionalProperties": False,
}


def generate_explainers(
    db: Session,
    settings: Settings,
    ai: AiClient,
    rfp_id: uuid.UUID,
    user_id: uuid.UUID | None,
    only: list[uuid.UUID] | None = None,
) -> int:
    """AI draft of a one-paragraph description per file (Emplay 'explainer'); people confirm or edit it."""
    rfp = db.get(Rfp, rfp_id)
    if rfp is None:
        return 0
    domain = db.get(BusinessDomain, rfp.business_domain_id)
    stmt = select(RfpFile).where(
        RfpFile.rfp_id == rfp_id, RfpFile.parse_status == "parsed", RfpFile.removed_at.is_(None), RfpFile.text_chars > 0
    )
    stmt = stmt.where(RfpFile.id.in_(only)) if only else stmt.where(RfpFile.explainer.is_(None))
    todo: list[tuple[RfpFile, AiRequest]] = []
    for f in db.execute(stmt).scalars().all():
        pages = (
            db.execute(select(DocumentPage.text).where(DocumentPage.file_id == f.id).order_by(DocumentPage.page_no))
            .scalars()
            .all()
        )
        sample = "\n\n".join(pages)[:12000]
        if not has_enough_text(sample):
            log.info("explainer_skipped", file_id=str(f.id), reason="insufficient_text")
            continue
        todo.append(
            (
                f,
                AiRequest(
                    skill="file-explainer",
                    tier="light",
                    system=(
                        "You help a bid team triage tender documents. Describe documents factually and briefly. "
                        "Never speculate beyond the text."
                    ),
                    instruction=(
                        "In one or two sentences, say what this document is (e.g. scope of work, addendum, "
                        "pricing schedule, drawing list, clarification responses), who issued it if stated, "
                        "and its main purpose for the bid. Return JSON."
                    ),
                    documents=[AiDocument(label="F1", title=f.filename, text=sample)],
                    json_schema=EXPLAINER_SCHEMA,
                    max_tokens=2000,
                    restore_pii=True,
                    tenant_id=rfp.tenant_id,
                    rfp_id=rfp.id,
                    user_id=user_id,
                    business_domain_id=rfp.business_domain_id,
                    business_domain_code=domain.code if domain else None,
                ),
            )
        )
    done = 0
    # Files are independent: their notes are requested at the same time (settings.ai_parallel_calls), in groups,
    # and saved after each group so people see them appear.
    size = max(1, settings.ai_parallel_calls)
    for start in range(0, len(todo), size):
        group = todo[start : start + size]
        results = complete_many(ai, db, [r for _, r in group], size)
        for (f, _), res in zip(group, results, strict=True):
            if isinstance(res, AiUnavailable):
                db.commit()
                return done
            if isinstance(res, Exception):
                log.warning("explainer_failed", file_id=str(f.id), code=getattr(res, "code", type(res).__name__))
                continue
            text = str((res.data or {}).get("explainer", "")).strip()
            if text:
                f.explainer = text[:2000]
                f.explainer_source = "ai"
                f.explainer_confirmed_at = None
                f.explainer_confirmed_by = None
                done += 1
        db.commit()
    return done
