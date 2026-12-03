"""RFP summary (Emplay Summary tab): executive summary, solicitation, compliance requirements, key dates and
requirement highlights.

The model only *proposes* content as schema-constrained JSON. Code then:
* keeps only citations that point at a page actually supplied (others are dropped and counted);
* turns missing values into "Not stated" in the UI (the model is told to write "Not stated", never to guess);
* parses dates deterministically and fills the RFP due date from the submission deadline when none is set.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from dateutil import parser as dateparser
from sqlalchemy import select
from sqlalchemy.orm import Session

from yrfp.ai.client import AiClient, AiDocument, AiRequest
from yrfp.ai.guard import has_enough_text
from yrfp.audit import service as audit
from yrfp.core.config import Settings
from yrfp.core.db import utcnow
from yrfp.models import BusinessDomain, DocumentPage, Rfp, RfpFile, RfpSummary, TenantSettings
from yrfp.rfps import proposal_types

SOLICITATION_FIELDS = [
    ("rfpNumber", "RFP / tender reference number"),
    ("issuer", "Issuing organisation"),
    ("contact", "Buyer contact person / e-mail / phone"),
    ("tenderType", "Type of procurement (tender, RFP, RFQ, EOI...)"),
    ("vertical", "Industry / business vertical"),
    ("estimatedValue", "Estimated contract value"),
    ("submissionDeadline", "Bid submission deadline (date and time as written)"),
    ("evaluationMethod", "How bids are evaluated (criteria, weights, pass/fail gates)"),
    ("periodOfPerformance", "Contract duration / delivery period"),
]

# Kept deliberately small: Anthropic compiles the schema into a grammar with a size limit, and nested citation
# objects plus nullable unions exceeded it ("compiled grammar is too large", live check 1 Dec 2026). So citations
# are page markers as strings ("F1 p.3") and missing values are "Not stated"; code converts and verifies both.
_CITES = {"type": "array", "items": {"type": "string"}}


def _obj(props: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


SUMMARY_SCHEMA: dict[str, Any] = _obj(
    {
        "executiveSummary": _obj({"text": {"type": "string"}, "citations": _CITES}),
        "solicitation": _obj(
            {key: _obj({"value": {"type": "string"}, "citations": _CITES}) for key, _ in SOLICITATION_FIELDS}
        ),
        "complianceRequirements": {
            "type": "array",
            "items": _obj({"text": {"type": "string"}, "citations": _CITES}),
        },
        "keyDates": {
            "type": "array",
            "items": _obj({"label": {"type": "string"}, "dateText": {"type": "string"}, "citations": _CITES}),
        },
        "highlights": {
            "type": "array",
            "items": _obj(
                {
                    "section": {"type": "string"},
                    "bullets": {
                        "type": "array",
                        "items": _obj(
                            {
                                "text": {"type": "string"},
                                "type": {"type": "string", "enum": ["mandatory", "good_to_have"]},
                                "citations": _CITES,
                            }
                        ),
                    },
                }
            ),
        },
    }
)


@dataclass
class Corpus:
    documents: list[AiDocument]
    files: list[dict[str, Any]]  # {label, fileId, filename, pages}
    truncated: bool


def build_corpus(db: Session, rfp: Rfp, max_chars: int) -> Corpus:
    """Main document first, then supporting files marked 'extract requirements'. Each page is labelled."""
    files = (
        db.execute(
            select(RfpFile)
            .where(
                RfpFile.rfp_id == rfp.id,
                RfpFile.removed_at.is_(None),
                RfpFile.superseded_at.is_(None),
                RfpFile.parse_status == "parsed",
                RfpFile.include_in_extraction.is_(True),
            )
            .order_by(RfpFile.role != "main", RfpFile.created_at)
        )
        .scalars()
        .all()
    )
    docs: list[AiDocument] = []
    meta: list[dict[str, Any]] = []
    used = 0
    truncated = False
    for idx, f in enumerate(files, start=1):
        label = f"F{idx}"
        pages = (
            db.execute(select(DocumentPage).where(DocumentPage.file_id == f.id).order_by(DocumentPage.page_no))
            .scalars()
            .all()
        )
        parts: list[str] = []
        for p in pages:
            if not p.text:
                continue
            block = f"[[{label} p.{p.page_no}{' - ' + p.label if p.label else ''}]]\n{p.text}"
            if used + len(block) > max_chars:
                truncated = True
                break
            parts.append(block)
            used += len(block)
        if parts:
            docs.append(AiDocument(label=label, title=f.filename, text="\n\n".join(parts)))
            meta.append({"label": label, "fileId": str(f.id), "filename": f.filename, "pages": f.page_count or 0})
        if truncated:
            break
    return Corpus(docs, meta, truncated)


_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
_UNAMBIGUOUS = [
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(rf"\b\d{{1,2}}(st|nd|rd|th)?\s+{_MONTH},?\s+\d{{4}}\b", re.IGNORECASE),
    re.compile(rf"\b{_MONTH}\s+\d{{1,2}}(st|nd|rd|th)?,?\s+\d{{4}}\b", re.IGNORECASE),
]


def parse_date(text: str | None) -> str | None:
    """ISO date (YYYY-MM-DD) for unambiguous written dates only; '05/06/2026' style dates are not guessed."""
    if not text:
        return None
    for pattern in _UNAMBIGUOUS:
        m = pattern.search(text)
        if m:
            try:
                return str(dateparser.parse(m.group(0), dayfirst=True).date().isoformat())
            except (ValueError, OverflowError):
                return None
    return None


_MARKER = re.compile(r"^\W*(F\d+)\W+p\.?\s*(\d+)\W*$", re.IGNORECASE)


def _parse_citation(c: Any) -> tuple[str | None, int | None]:
    """Accepts a page marker string ("F1 p.3", "[[F1 p.3]]") or a {file, page} object."""
    if isinstance(c, dict):
        page = c.get("page")
        return str(c.get("file")), page if isinstance(page, int) else None
    m = _MARKER.match(str(c))
    return (m.group(1).upper(), int(m.group(2))) if m else (None, None)


def _clean_citations(raw: Any, files: dict[str, dict[str, Any]], dropped: list[int]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in raw or []:
        label, page = _parse_citation(c)
        meta = files.get(label or "")
        if meta is None or not isinstance(page, int) or page < 1 or page > max(meta["pages"], 1):
            dropped[0] += 1
            continue
        cite = {"fileId": meta["fileId"], "filename": meta["filename"], "label": meta["label"], "page": page}
        if cite not in out:
            out.append(cite)
    return out


def postprocess(raw: dict[str, Any], corpus: Corpus) -> tuple[dict[str, Any], int]:
    files = {f["label"]: f for f in corpus.files}
    dropped = [0]

    def cites(x: dict[str, Any]) -> list[dict[str, Any]]:
        return _clean_citations(x.get("citations"), files, dropped)

    def text(v: Any) -> str | None:
        s = (str(v).strip() if v is not None else "") or None
        return None if s and s.lower() in {"not stated", "n/a", "none", "unknown", "null"} else s

    ex = raw.get("executiveSummary") or {}
    sol_raw = raw.get("solicitation") or {}
    solicitation: dict[str, Any] = {}
    for key, _ in SOLICITATION_FIELDS:
        item = sol_raw.get(key) or {}
        value = text(item.get("value"))
        solicitation[key] = {"value": value, "citations": cites(item) if value else []}
    solicitation["submissionDeadline"]["dateIso"] = parse_date(solicitation["submissionDeadline"]["value"])

    data: dict[str, Any] = {
        "executiveSummary": {"text": text(ex.get("text")) or "", "citations": cites(ex)},
        "solicitation": solicitation,
        "complianceRequirements": [
            {"text": t, "citations": cites(c)}
            for c in raw.get("complianceRequirements") or []
            if (t := text(c.get("text")))
        ],
        "keyDates": [
            {
                "label": text(d.get("label")) or "Date",
                "dateText": text(d.get("dateText")) or "",
                "dateIso": parse_date(d.get("dateText")),
                "citations": cites(d),
            }
            for d in raw.get("keyDates") or []
            if text(d.get("dateText"))
        ],
        "highlights": [
            {
                "section": text(h.get("section")) or "General",
                "bullets": [
                    {
                        "text": t,
                        "type": b.get("type") if b.get("type") in ("mandatory", "good_to_have") else "mandatory",
                        "citations": cites(b),
                    }
                    for b in h.get("bullets") or []
                    if (t := text(b.get("text")))
                ],
            }
            for h in raw.get("highlights") or []
        ],
        "files": corpus.files,
    }
    data["highlights"] = [h for h in data["highlights"] if h["bullets"]]
    return data, dropped[0]


def _prompts(rfp: Rfp, context: str, type_names: list[str], company: str) -> tuple[str, str]:
    scope_note = (
        f"The bid team will respond with these proposal type(s): {', '.join(type_names)}. In the executive "
        "summary, say which part of the scope each proposal type covers and flag any scope that none of them "
        "covers.\n"
        if type_names
        else ""
    )
    system = (
        f"You are a senior bid analyst at {company}. You read buyer tender documents and brief the bid team.\n"
        f"Business context:\n{context}\n"
        "Rules:\n"
        '- Use only information stated in the documents. If something is not stated, write exactly "Not stated" '
        "for that value; never estimate, infer or invent values, dates, names or requirements.\n"
        "- Every statement must cite the page(s) it comes from using the page markers, e.g. [[F1 p.12]] means "
        'file "F1", page 12; cite it as the string "F1 p.12".\n'
        "- Quote dates exactly as written in the documents.\n"
        "- Write in clear, professional British English."
    )
    instruction = (
        f'Analyse the tender "{rfp.title}" and return JSON with:\n'
        "1. executiveSummary: one paragraph (120-220 words) for the bid team: what is being bought, the scope, the "
        "key technical and commercial demands, the main risks and anything that rules bidders out.\n"
        + scope_note
        + '2. solicitation: the listed fields (value "Not stated" when not stated): '
        + "; ".join(f"{k} = {d}" for k, d in SOLICITATION_FIELDS)
        + ".\n"
        "3. complianceRequirements: mandatory certifications, standards, regulations, licences and qualification "
        "gates bidders must meet (one item each).\n"
        "4. keyDates: procurement and project milestones with the date text as written (submission, clarification "
        "deadline, site visit, award, kick-off, FAT/SAT, warranty...).\n"
        "5. highlights: for each top-level section of the main document, the 2-6 most important requirements, each "
        'classified "mandatory" (shall/must/required) or "good_to_have" (should/may/preferred).'
    )
    return system, instruction


def generate_summary(
    db: Session,
    settings: Settings,
    ai: AiClient,
    rfp_id: uuid.UUID,
    user_id: uuid.UUID | None,
    job_id: uuid.UUID | None = None,
) -> RfpSummary:
    rfp = db.get(Rfp, rfp_id)
    if rfp is None:
        raise ValueError("RFP not found")
    summary = db.get(RfpSummary, rfp_id) or RfpSummary(rfp_id=rfp_id)
    db.add(summary)
    summary.status, summary.error, summary.job_id, summary.requested_by = "running", None, job_id, user_id
    db.commit()

    domain = db.get(BusinessDomain, rfp.business_domain_id)
    domain_code = domain.code if domain else ""
    ts = db.get(TenantSettings, rfp.tenant_id)
    company = (ts.responding_company if ts else "") or "Yokogawa"
    corpus = build_corpus(db, rfp, settings.summary_max_chars)
    if not corpus.documents or not has_enough_text(*(d.text for d in corpus.documents)):
        summary.status = "failed"
        summary.error = "No processed tender text is available. Upload the main document and wait for processing."
        db.commit()
        return summary

    context, type_names = proposal_types.business_context(db, rfp)
    system, instruction = _prompts(rfp, context, type_names, company)
    try:
        result = ai.complete(
            db,
            AiRequest(
                skill="rfp-summary",
                tier="heavy",
                system=system,
                instruction=instruction,
                documents=corpus.documents,
                json_schema=SUMMARY_SCHEMA,
                max_tokens=32000,
                restore_pii=True,
                tenant_id=rfp.tenant_id,
                rfp_id=rfp.id,
                user_id=user_id,
                business_domain_id=rfp.business_domain_id,
                business_domain_code=domain_code,
            ),
        )
    except Exception as exc:
        db.rollback()
        summary = db.get(RfpSummary, rfp_id) or summary
        summary.status = "failed"
        summary.error = getattr(exc, "detail", None) or str(exc) or "The summary could not be generated."
        db.commit()
        raise
    data, dropped = postprocess(result.data or {}, corpus)
    summary.data = data
    summary.status = "ready"
    summary.model, summary.provider = result.model, result.provider
    summary.source_files = corpus.files
    summary.truncated = corpus.truncated
    summary.dropped_citations = dropped
    summary.generated_at = utcnow()
    summary.version = (summary.version or 0) + 1

    deadline_iso = data["solicitation"]["submissionDeadline"].get("dateIso")
    if rfp.due_at is None and deadline_iso:
        rfp.due_at = datetime.fromisoformat(deadline_iso + "T00:00:00+00:00")
        rfp.version += 1
        audit.record(
            db,
            tenant_id=rfp.tenant_id,
            actor_id=user_id,
            action="rfp.due_from_summary",
            entity_type="rfp",
            entity_id=rfp.id,
            business_domain_id=rfp.business_domain_id,
            after={"due_at": deadline_iso},
        )
    audit.record(
        db,
        tenant_id=rfp.tenant_id,
        actor_id=user_id,
        action="rfp.summary_generated",
        entity_type="rfp",
        entity_id=rfp.id,
        business_domain_id=rfp.business_domain_id,
        after={
            "model": result.model,
            "files": len(corpus.files),
            "truncated": corpus.truncated,
            "dropped_citations": dropped,
        },
    )
    db.commit()
    return summary
