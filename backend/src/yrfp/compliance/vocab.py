"""Compliance vocabularies: codes mapped to canonical statuses, and conversion between vocabularies (BR-060)."""

from __future__ import annotations

from typing import Any

from yrfp.models.compliance import CANONICAL_STATUSES, ComplianceVocabulary

CANONICAL_LABELS: dict[str, str] = {
    "comply": "Comply",
    "comply_with_clarification": "Comply with clarification / Noted",
    "enhancement": "Enhancement",
    "alternative": "Alternative",
    "deviation": "Deviation / Variation",
    "exception": "Exception / Excluded",
    "option": "Option",
    "not_applicable": "Not applicable",
    "manual_check": "Requires manual check",
}
# Statements that belong on a deviation list (the bidder departs from the requirement).
DEVIATION_CANONICAL = frozenset({"alternative", "deviation", "exception", "option"})


def codes(v: ComplianceVocabulary) -> list[dict[str, Any]]:
    return [c for c in (v.codes or []) if isinstance(c, dict) and c.get("code")]


def canonical_of(v: ComplianceVocabulary, code: str | None) -> str | None:
    if not code:
        return None
    return next((str(c["canonical"]) for c in codes(v) if c["code"] == code), None)


def label_of(v: ComplianceVocabulary, code: str | None) -> str | None:
    if not code:
        return None
    return next((str(c.get("label") or c["code"]) for c in codes(v) if c["code"] == code), None)


def convert(source: ComplianceVocabulary, code: str | None, target: ComplianceVocabulary) -> str | None:
    """The code in ``target`` with the same canonical status (first one listed), or None when there is none."""
    if not code:
        return None
    if source.id == target.id:
        return code if any(c["code"] == code for c in codes(target)) else None
    canonical = canonical_of(source, code)
    if canonical is None:
        return None
    return next((str(c["code"]) for c in codes(target) if c["canonical"] == canonical), None)


def validate_codes(raw: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Clean a vocabulary definition: unique non-empty codes, a known canonical status for each."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for c in raw:
        code = str(c.get("code") or "").strip()
        label = str(c.get("label") or "").strip() or code
        canonical = str(c.get("canonical") or "").strip()
        if not code or len(code) > 16:
            raise ValueError("Each code needs 1-16 characters.")
        if code in seen:
            raise ValueError(f"The code {code!r} is listed twice.")
        if canonical not in CANONICAL_STATUSES:
            raise ValueError(f"The code {code!r} needs one of the internal statuses.")
        seen.add(code)
        out.append({"code": code, "label": label[:80], "canonical": canonical})
    if not out:
        raise ValueError("A vocabulary needs at least one code.")
    return out


def ordered_for_ai(v: ComplianceVocabulary) -> list[str]:
    """Codes with the plain "comply" ones first (the schema enum order; stable for tests and the mock provider)."""
    cs = codes(v)
    return [str(c["code"]) for c in cs if c["canonical"] == "comply"] + [
        str(c["code"]) for c in cs if c["canonical"] != "comply"
    ]
