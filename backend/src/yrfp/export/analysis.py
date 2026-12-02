"""Deterministic template analysis: DOCX master → manifest proposal (AI_WORKFLOW §9 step 1).

Finds the top-level headings (built-in or custom heading styles, by outline level), placeholder tokens in body,
headers and footers (``<<…>>``, ``«…»``, ``{{…}}``, ``[[…]]``, tagged content controls), instruction paragraphs to
strip, and the styles to use for generated content. Proposes a fill mode, a requirement-type mapping and a
guidance line per section and a data binding per placeholder. An Admin reviews and accepts the manifest.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from typing import Any

from docx.oxml.ns import qn

from yrfp.export import docx_tools as dt

MAX_SECTIONS = 120

_BINDING_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"yokogawa\s*ref|our\s*ref|proposal\s*(no|number|ref)|quotation\s*(no|number)|doc(ument)?\s*(no|number)"
                r"|\btls\b|\bamb\b|revision|\brev\b", re.I), "ask"),
    (re.compile(r"rfq|enquiry|inquiry|tender\s*(no|number|ref)|bid\s*(no|number)|customer\s*ref|client\s*ref"
                r"|reference\s*(no|number)", re.I), "rfp.reference_number"),
    (re.compile(r"prepared\s*by|author|bid\s*manager|issued\s*by", re.I), "actor.name"),
    (re.compile(r"deadline|due\s*date|closing\s*date|submission\s*date", re.I), "rfp.due_date"),
    (re.compile(r"date|today", re.I), "today"),
    (re.compile(r"customer|client|buyer|purchaser|end\s*user|company\s*name|owner\s*company", re.I), "rfp.customer"),
    (re.compile(r"tender\s*title|project\s*(title|name)|rfp\s*title|title|\bproject\b|tender", re.I), "rfp.title"),
    (re.compile(r"proposal\s*manager|rfp\s*owner|\bowner\b", re.I), "rfp.owner"),
    (re.compile(r"industry|vertical|sector", re.I), "rfp.vertical"),
    (re.compile(r"domain|business\s*unit", re.I), "rfp.domain"),
    (re.compile(r"version", re.I), "export.version"),
]  # fmt: skip

_TYPE_RULES: list[tuple[re.Pattern[str], list[str]]] = [
    (re.compile(r"scope|supply|deliverable|bill of material", re.I), ["scope"]),
    (re.compile(r"technical|solution|system|architecture|functional|design|module|hardware|software|proposed", re.I),
     ["technical"]),
    (re.compile(r"training", re.I), ["training"]),
    (re.compile(r"support|warranty|maintenance|service level|after.sales|spare", re.I), ["support"]),
    (re.compile(r"execution|implementation|installation|commissioning|project plan|delivery", re.I), ["delivery"]),
    (re.compile(r"schedule|timeline|milestone", re.I), ["timeline"]),
    (re.compile(r"quality|\bqa\b|\bqc\b|inspection|testing|\bfat\b|\bsat\b", re.I), ["quality"]),
    (re.compile(r"safety|\bhse\b|\bsil\b", re.I), ["safety"]),
    (re.compile(r"security|cyber", re.I), ["security"]),
    (re.compile(r"compliance|deviation|exception|clarification", re.I), ["compliance"]),
    (re.compile(r"legal|contract", re.I), ["legal"]),
]  # fmt: skip
_RESPONSES = re.compile(
    r"response to (the )?(customer|client)?\s*requirements|requirements? responses?|compliance statement"
    r"|responses? to (the )?(rfp|rfq|tender|specification)|technical responses?"
    r"|table of compliance|compliance (matrix|table)",
    re.I,
)
_COMMERCIAL = re.compile(r"commercial|price|pricing|cost|per diem|payment|terms and conditions", re.I)
_SUMMARY = re.compile(r"executive summary|summary|introduction|overview", re.I)


@dataclass
class SectionProposal:
    ordinal: int
    heading_text: str
    heading_level: int
    style_name: str | None
    body_chars: int
    subheadings: list[str]
    first_text: str
    fill_mode: str
    is_optional: bool
    requirement_types: list[str]
    guidance: str


@dataclass
class PlaceholderProposal:
    token: str
    label: str
    binding: str
    occurrences: int


@dataclass
class Analysis:
    sections: list[SectionProposal] = field(default_factory=list)
    placeholders: list[PlaceholderProposal] = field(default_factory=list)
    boilerplate: list[dict[str, Any]] = field(default_factory=list)
    styles: dict[str, Any] = field(default_factory=dict)
    archetype: str = "skeleton"
    warnings: list[str] = field(default_factory=list)


class TemplateUnsupported(ValueError):
    pass


def suggest_binding(token: str) -> str:
    label = dt.token_label(token)
    if token.startswith("sdt:"):
        label = token[4:]
    for rx, binding in _BINDING_RULES:
        if rx.search(label):
            return binding
    return "ask"


def requirement_types(heading: str) -> list[str]:
    out: list[str] = []
    for rx, types in _TYPE_RULES:
        if rx.search(heading):
            out.extend(t for t in types if t not in out)
    return out


def guidance_for(heading: str, fill_mode: str, types: list[str]) -> str:
    if fill_mode == "responses":
        return "Response chapter: one heading per requirement with its approved answer, in requirement order."
    if fill_mode == "keep":
        return "Kept as in the template (standard text); placeholders are filled."
    if fill_mode == "placeholders_only":
        return "Only placeholders are filled."
    about = f" about {', '.join(types)}" if types else ""
    return f"Write the '{heading}' section from the approved answers{about}; no new facts, no prices."


def _style_id_by_name(doc: Any, name: str, kind: str) -> str | None:
    for st in doc.styles.element.findall(qn("w:style")):
        n = st.find(qn("w:name"))
        if st.get(qn("w:type")) == kind and n is not None and (n.get(qn("w:val")) or "").lower() == name:
            return str(st.get(qn("w:styleId")))
    return None


def _style_has_numbering(doc: Any, style_id: str) -> bool:
    for st in doc.styles.element.findall(qn("w:style")):
        if st.get(qn("w:styleId")) == style_id:
            ppr = st.find(qn("w:pPr"))
            return ppr is not None and ppr.find(qn("w:numPr")) is not None
    return False


def analyse(data: bytes, depth: int = 1) -> Analysis:
    try:
        doc = dt.load(data)
    except Exception as exc:  # python-docx raises several types for broken packages
        raise TemplateUnsupported("The file is not a Word document that can be read (DOCX).") from exc
    styles = dt.style_info(doc)
    result = Analysis()
    body = doc.element.body
    if any(True for _ in body.iter(qn("w:ins"))) or any(True for _ in body.iter(qn("w:del"))):
        result.warnings.append(
            "The template contains tracked changes: accept or reject them in Word, then upload again."
        )
    if any(True for _ in body.iter(qn("w:commentRangeStart"))):
        result.warnings.append("The template contains review comments: they are removed from every export.")
    if any("MERGEFIELD" in (it.text or "") for it in body.iter(qn("w:instrText"))):
        result.warnings.append(
            "Mail-merge fields (MERGEFIELD) are not filled; use text placeholders such as <<Customer>> instead."
        )

    ranges = dt.top_sections(doc, styles, depth)
    if not ranges:
        result.warnings.append(
            "No headings were found. The response chapter will be added at the end of the document. Use Word "
            "heading styles (or custom styles with an outline level) for chapter titles."
        )
    if len(ranges) > MAX_SECTIONS:
        ranges = ranges[:MAX_SECTIONS]
        result.warnings.append(f"Only the first {MAX_SECTIONS} chapters are listed.")
    response_seen = False
    for k, rng in enumerate(ranges, start=1):
        texts = dt.range_text(doc, rng)
        heading = rng.heading.text[:500]
        chars = sum(len(t) for t in texts)
        context = f"{rng.parent or ''} {heading}"
        types = requirement_types(context)
        optional = False
        only_instructions = bool(texts) and all(re.fullmatch(r"\[.*\]", t) for t in texts)
        if not response_seen and _RESPONSES.search(heading):
            mode, response_seen = "responses", True
        elif _COMMERCIAL.search(context):
            mode, optional = "keep", True
        elif rng.has_children and not texts:
            mode = "keep"  # nothing of its own to write: its sub-chapters carry the content
        elif only_instructions or (chars < 400 and (types or _SUMMARY.search(heading))):
            mode = "synthesise"
        else:
            mode = "keep"
        sid = rng.heading.style_id
        result.sections.append(
            SectionProposal(
                ordinal=k,
                heading_text=heading,
                heading_level=rng.heading.level,
                style_name=styles.names.get(sid, sid) if sid else None,
                body_chars=chars,
                subheadings=[s.text[:200] for s in rng.subheadings[:40]],
                first_text=" ".join(texts)[:600],
                fill_mode=mode,
                is_optional=optional,
                requirement_types=types,
                guidance=guidance_for(heading, mode, types),
            )
        )
    if any(s.fill_mode == "keep" and s.is_optional for s in result.sections):
        result.warnings.append(
            "Commercial / pricing chapters are kept as in the template: prices are not generated (Q-25)."
        )
    if result.sections:
        med = statistics.median(s.body_chars for s in result.sections)
        result.archetype = "skeleton" if med < 400 else "master"

    for token, n in sorted(dt.placeholder_tokens(doc).items()):
        label = token[4:] if token.startswith("sdt:") else dt.token_label(token)
        result.placeholders.append(
            PlaceholderProposal(token=token[:200], label=label[:200], binding=suggest_binding(token), occurrences=n)
        )

    seen: set[str] = set()
    for el in dt.body_blocks(doc):
        for p in dt.paragraphs(el) if el.tag != qn("w:p") else [el]:
            if dt.heading_level(p, styles) or not dt.is_instruction(p, styles):
                continue
            text = " ".join(dt.para_text(p).split())[:500]
            if text not in seen:
                seen.add(text)
                result.boilerplate.append({"text": text, "reason": "Instruction to the author", "strip": True})

    bullet = _style_id_by_name(doc, "list bullet", "paragraph") or _style_id_by_name(doc, "list paragraph", "paragraph")
    result.styles = {
        "headings": {str(k): v for k, v in dt.heading_style_ids(doc, styles).items()},
        "body": dt.common_body_style(doc, styles),
        "bullet": bullet,
        "bulletNumbered": bool(bullet and _style_has_numbering(doc, bullet)),
        "table": _style_id_by_name(doc, "table grid", "table"),
        "topLevel": min((r.heading.level for r in ranges), default=1),
    }
    return result
