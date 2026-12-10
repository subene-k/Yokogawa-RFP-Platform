"""AI steps of the export (both optional; the export works without AI):

* ``template-analysis`` (light tier): one guidance line per template chapter, inferred from its title and text.
  Only chapters nobody edited are updated.
* ``export-synthesise`` (standard tier): writes a ``synthesise`` chapter (e.g. Executive Summary, Scope of Supply)
  from the RFP's **approved** answers mapped to it. No new facts, no prices; the output is paragraphs, bullet lists and
  Markdown tables (equipment, software, responsibility and schedule lists).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from yrfp.ai.client import AiClient, AiDocument, AiError, AiRequest, AiUnavailable
from yrfp.models import BusinessDomain, Rfp, TenantSettings
from yrfp.models.export import ExportTemplate, TemplateSection

GUIDANCE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "sections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"ordinal": {"type": "integer"}, "guidance": {"type": "string"}},
                "required": ["ordinal", "guidance"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["sections"],
    "additionalProperties": False,
}

SYNTH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"paragraphs": {"type": "array", "items": {"type": "string"}}},
    "required": ["paragraphs"],
    "additionalProperties": False,
}

MAX_ANSWERS = 15
MAX_ANSWER_CHARS = 900


def suggest_guidance(db: Session, ai: AiClient, template: ExportTemplate, user_id: uuid.UUID | None) -> int:
    """Fill AI guidance for unedited chapters. Returns how many chapters were updated (0 if AI is off or fails)."""
    sections = list(
        db.execute(
            select(TemplateSection).where(TemplateSection.template_id == template.id).order_by(TemplateSection.ordinal)
        ).scalars()
    )
    todo = [s for s in sections if not s.edited and s.guidance_source == "title"]
    if not todo:
        return 0
    domain = db.get(BusinessDomain, template.business_domain_id)
    outline = "\n".join(
        f"{s.ordinal}. {s.heading_text} [fill mode: {s.fill_mode}]"
        + (f" — sub-headings: {', '.join(s.subheadings[:12])}" if s.subheadings else "")
        for s in todo
    )
    try:
        result = ai.complete(
            db,
            AiRequest(
                skill="template-analysis",
                tier="light",
                system=(
                    "You help a proposal team configure a Word proposal template. For each chapter give one short "
                    "instruction (max 30 words) telling the writer what the chapter must contain, inferred from its "
                    "title and sub-headings. Do not invent customer facts. Never mention prices."
                ),
                instruction="Give guidance for each chapter by its ordinal.",
                documents=[AiDocument(label="TEMPLATE", title=template.name, text=outline)],
                json_schema=GUIDANCE_SCHEMA,
                max_tokens=2000,
                tenant_id=template.tenant_id,
                user_id=user_id,
                business_domain_id=template.business_domain_id,
                business_domain_code=domain.code if domain else None,
            ),
        )
    except (AiUnavailable, AiError):
        return 0
    by_ordinal = {s.ordinal: s for s in todo}
    updated = 0
    for item in (result.data or {}).get("sections", []):
        s = by_ordinal.get(item.get("ordinal"))
        text = " ".join(str(item.get("guidance") or "").split())[:500]
        if s is not None and text:
            s.guidance, s.guidance_source = text, "ai"
            updated += 1
    return updated


@dataclass
class Answer:
    ref: str
    name: str
    text: str


@dataclass
class SynthOutcome:
    paragraphs: list[str]
    model: str | None = None
    error: str | None = None


@dataclass
class Passage:
    """An approved content-library passage (Yokogawa past proposals, training packs, product documents)."""

    title: str
    page: int | None
    text: str


MAX_PASSAGES = 4
MAX_PASSAGE_CHARS = 1500


def synthesise(
    db: Session,
    ai: AiClient,
    rfp: Rfp,
    *,
    heading: str,
    guidance: str,
    answers: list[Answer],
    user_id: uuid.UUID | None,
    parent: str | None = None,
    library: list[Passage] | None = None,
) -> SynthOutcome:
    """Write one chapter from the RFP's approved answers (A labels) and approved library passages (L labels):
    answers are the facts of this bid; library passages give Yokogawa's standard descriptions and the structure of
    past proposals, never another customer's names, quantities or prices (Q-57, D-092)."""
    library = (library or [])[:MAX_PASSAGES]
    if not answers and not library:
        return SynthOutcome([], error="no_sources")
    ts = db.get(TenantSettings, rfp.tenant_id)
    company = (ts.responding_company if ts else "") or "Yokogawa"
    domain = db.get(BusinessDomain, rfp.business_domain_id)
    docs: list[AiDocument] = []
    if answers:
        blocks = [
            f"[[A{i}]] {a.ref} {a.name}\n{a.text[:MAX_ANSWER_CHARS]}" for i, a in enumerate(answers[:MAX_ANSWERS], 1)
        ]
        docs.append(AiDocument(label="ANSWERS", title="Approved answers for this tender", text="\n\n".join(blocks)))
    if library:
        blocks = [
            f"[[L{i}]] {x.title}{f', p.{x.page}' if x.page else ''}\n{' '.join(x.text.split())[:MAX_PASSAGE_CHARS]}"
            for i, x in enumerate(library, 1)
        ]
        docs.append(AiDocument(label="LIBRARY", title="Approved Yokogawa content", text="\n\n".join(blocks)))
    chapter = f"{parent} > {heading}" if parent else heading
    try:
        result = ai.complete(
            db,
            AiRequest(
                skill="export-synthesise",
                tier="standard",
                system="\n".join(
                    [
                        f'You write one chapter of {company}\'s proposal for the tender "{rfp.title}"'
                        + (f" issued by {rfp.customer}." if rfp.customer else "."),
                        "Rules:",
                        "- Facts about this bid (scope, quantities, dates, compliance) come only from the approved "
                        "answers (A1, A2, ...).",
                        "- Library passages (L1, L2, ...) are Yokogawa's standard texts and past proposals for OTHER "
                        "customers: reuse their wording for Yokogawa products, services and methods, but never copy "
                        "another customer's name, site, quantities, dates or prices.",
                        "- Do not invent products, certifications, guarantees or prices. If the sources say little, "
                        "write a short chapter.",
                        "- Write for the customer: clear and factual, no marketing superlatives, no internal notes, no "
                        "source labels.",
                        "- 1 to 6 paragraphs; a line starting with '- ' becomes a bullet point.",
                        "- Lists of equipment, software, services, responsibilities or schedule steps that have "
                        "several attributes (quantity, description, supplier, duration): write them as one Markdown "
                        "table in a single paragraph item, header row first ('| Item | Description | Qty |'), one row "
                        "per entry, at most 8 columns, quantities only from the answers.",
                    ]
                ),
                instruction=f"CHAPTER: {chapter}\nGUIDANCE: {guidance}\nWrite the chapter text.",
                documents=docs,
                json_schema=SYNTH_SCHEMA,
                max_tokens=2000,
                restore_pii=True,
                tenant_id=rfp.tenant_id,
                rfp_id=rfp.id,
                user_id=user_id,
                business_domain_id=rfp.business_domain_id,
                business_domain_code=domain.code if domain else None,
            ),
        )
    except AiUnavailable:
        return SynthOutcome([], error="ai_unavailable")
    except AiError as exc:
        return SynthOutcome([], error=(exc.code or "ai_error")[:100])
    paras = [_clean_paragraph(str(p)) for p in (result.data or {}).get("paragraphs", [])]
    return SynthOutcome([p for p in paras if p][:12], model=result.model)


def _clean_paragraph(p: str) -> str:
    """Collapse whitespace in prose; keep the line structure of bullet lists and Markdown tables."""
    lines = [line.strip() for line in p.strip().splitlines() if line.strip()]
    if any(line.startswith("|") for line in lines):
        return "\n".join(lines)
    if p.lstrip().startswith("- "):
        return p.strip()
    return " ".join(p.split())
