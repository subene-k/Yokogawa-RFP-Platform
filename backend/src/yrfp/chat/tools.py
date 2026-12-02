"""Deterministic chat tools (AI_WORKFLOW §8): answered from the database, never from model memory, no AI call.

* ``unanswered`` - requirement sections with no current answer.
* ``mandatory`` - mandatory requirements with their status and whether they are answered.
* ``gaps`` - missing evidence, compliance gaps (AI verdict or code), answers with unsupported paragraphs or stated
  gaps, and unanswered mandatory requirements.
* ``key_dates`` - the key dates from the RFP summary (with their source pages).

A question selects a tool when the user clicks a quick action, or when it is plainly a list request
("list the unanswered requirements", "which mandatory requirements..."). Anything else goes to retrieval + AI.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from yrfp.auth.principal import Principal
from yrfp.compliance import service as compliance
from yrfp.models import Rfp, RfpSummary, Section

TOOLS = ("unanswered", "mandatory", "gaps", "key_dates")
MAX_ROWS = 200
GAP_STATUSES = {"non_compliant", "missing", "partially_compliant"}
GAP_CANONICAL = {"deviation", "non_compliant"}

_LIST = r"^\s*(please\s+)?(list|show|give|what|which|find|are there)\b"
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("mandatory", re.compile(_LIST + r".*\bmandatory\b.*\b(requirements?|items?|sections?|clauses?)\b", re.I)),
    ("unanswered", re.compile(_LIST + r".*\b(unanswered|not (yet )?answered|without (an )?answers?|open)\b", re.I)),
    ("gaps", re.compile(_LIST + r".*\b(gaps?|missing evidence|non[- ]?complian\w*|deviations?)\b", re.I)),
    ("key_dates", re.compile(_LIST + r".*\b(key dates?|deadlines?|milestones?|due dates?)\b", re.I)),
]


@dataclass
class ToolResult:
    tool: str
    text: str
    items: list[dict[str, Any]] = field(default_factory=list)


def detect(question: str) -> str | None:
    for tool, pat in _PATTERNS:
        if pat.search(question):
            return tool
    return None


def _row(s: Section, **extra: Any) -> dict[str, Any]:
    return {
        "sectionId": str(s.id),
        "path": s.path,
        "name": s.name,
        "status": s.status or "pending",
        "requiredLevel": s.required_level,
        **extra,
    }


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def run(db: Session, principal: Principal, rfp: Rfp, tool: str) -> ToolResult:
    sections = compliance.requirement_sections(db, rfp.id)
    answers = compliance.current_responses(db, [s.id for s in sections])

    if tool == "unanswered":
        rows = [_row(s) for s in sections if s.id not in answers]
        text = (
            f"{_plural(len(rows), 'requirement')} of {len(sections)} have no answer yet."
            if sections
            else "This RFP has no extracted requirements yet."
        )
        return ToolResult(tool, text, rows[:MAX_ROWS])

    if tool == "mandatory":
        mand = [s for s in sections if s.required_level == "mandatory"]
        rows = [_row(s, answered=s.id in answers) for s in mand]
        open_ = sum(1 for r in rows if not r["answered"])
        text = (
            f"{_plural(len(rows), 'mandatory requirement')}; {open_} not answered yet."
            if rows
            else "No requirement is marked mandatory in this RFP."
        )
        return ToolResult(tool, text, rows[:MAX_ROWS])

    if tool == "gaps":
        by_id = {s.id: s for s in sections}
        out: list[dict[str, Any]] = []
        for r in compliance.build_rows(db, principal, rfp, sections):
            if r.skipped:
                continue
            s = by_id.get(uuid.UUID(r.section_id))
            if s is None:
                continue
            reasons: list[str] = []
            if r.required_level == "mandatory" and not r.has_response:
                reasons.append("Mandatory, not answered")
            if r.evidence_required and r.evidence_count == 0:
                reasons.append("Evidence missing")
            if r.canonical in GAP_CANONICAL:
                reasons.append(f"Compliance code {r.code}")
            elif r.verdict is not None and r.verdict.ai_status in GAP_STATUSES and not r.verdict.stale:
                reasons.append(f"AI compliance check: {r.verdict.ai_status.replace('_', ' ')}")
            a = answers.get(s.id)
            if a is not None and (a.unsupported or []):
                reasons.append(f"{_plural(len(a.unsupported), 'paragraph')} without sources")
            if a is not None and (a.gaps or []):
                reasons.append("Answer states gaps: " + "; ".join(str(g) for g in a.gaps[:3]))
            if reasons:
                out.append(_row(s, reasons=reasons))
        text = (
            f"{_plural(len(out), 'requirement')} with gaps or missing evidence."
            if out
            else "No gaps found: every answered requirement has its evidence and no compliance gap is recorded."
        )
        return ToolResult(tool, text, out[:MAX_ROWS])

    if tool == "key_dates":
        summary = db.get(RfpSummary, rfp.id)
        dates = ((summary.data or {}).get("keyDates") or []) if summary and summary.status == "ready" else []
        rows = [
            {
                "label": d.get("label"),
                "dateText": d.get("dateText"),
                "dateIso": d.get("dateIso"),
                "citations": d.get("citations") or [],
            }
            for d in dates
        ]
        if rows:
            text = f"{_plural(len(rows), 'key date')} from the RFP summary."
        elif summary is None or summary.status != "ready":
            text = "The RFP summary is not ready yet, so no key dates are available. Generate it on the Summary tab."
        else:
            text = "The RFP summary lists no key dates."
        return ToolResult(tool, text, rows)

    raise ValueError(tool)
