"""AI steps of the export (both optional; the export works without AI):

* ``template-analysis`` (light tier): one guidance line per template chapter, inferred from its title and text.
  Only chapters nobody edited are updated.
* ``export-synthesise`` (standard tier): writes a ``synthesise`` chapter (e.g. Executive Summary, Scope of Supply)
  from the RFP's **approved** answers mapped to it. No new facts, no prices; the output is plain paragraphs.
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

MAX_ANSWERS = 40
MAX_ANSWER_CHARS = 1500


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


def synthesise(
    db: Session,
    ai: AiClient,
    rfp: Rfp,
    *,
    heading: str,
    guidance: str,
    answers: list[Answer],
    user_id: uuid.UUID | None,
) -> SynthOutcome:
    if not answers:
        return SynthOutcome([], error="no_answers")
    ts = db.get(TenantSettings, rfp.tenant_id)
    company = (ts.responding_company if ts else "") or "Yokogawa"
    domain = db.get(BusinessDomain, rfp.business_domain_id)
    blocks = [f"[[A{i}]] {a.ref} {a.name}\n{a.text[:MAX_ANSWER_CHARS]}" for i, a in enumerate(answers[:MAX_ANSWERS], 1)]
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
                        "- Use only facts stated in the approved answers supplied (A1, A2, ...). Do not add products, "
                        "quantities, dates, certifications, guarantees or prices that are not in them.",
                        "- Write for the customer: clear, factual, no marketing superlatives, no internal notes, no "
                        "answer labels.",
                        "- 1 to 6 paragraphs; a line starting with '- ' becomes a bullet point.",
                    ]
                ),
                instruction=f"CHAPTER: {heading}\nGUIDANCE: {guidance}\nWrite the chapter text.",
                documents=[AiDocument(label="ANSWERS", title="Approved answers", text="\n\n".join(blocks))],
                json_schema=SYNTH_SCHEMA,
                max_tokens=4000,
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
    paras = [" ".join(str(p).split()) if not str(p).lstrip().startswith("- ") else str(p).strip()
             for p in (result.data or {}).get("paragraphs", [])]  # fmt: skip
    return SynthOutcome([p for p in paras if p][:12], model=result.model)
