"""Master proposal catalogues (Phase 12, D-118).

A catalogue is the client's master proposal table of contents for one proposal type: every section with its
core / conditional rule, trigger codes, owners and content source, the master-code legend, and the section that
answers each code. It ships as versioned JSON in this package (built by ``scripts/build_master_toc_catalog.py``)
together with the client's template files in ``assets/``, so every server receives them through CI/CD.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from typing import Any

_PKG = "yrfp.outline"
CATALOGS = {"des-tms": "des_tms_v1.json"}
PROPOSAL_TYPE_CATALOG = {"DES-TMS": "des-tms"}

UNMAPPED = "U1"
CANDIDATE_NEW = "U2"
OUT_OF_SCOPE = "U3"
REVIEW_CODES = frozenset({UNMAPPED, CANDIDATE_NEW})

ROLE_LABELS = {
    "proposal_manager": "Proposal manager",
    "solution_engineer": "Solution engineer",
    "project_manager": "Project manager",
    "resource_manager": "Resource manager",
    "service_manager": "Service manager",
    "commercial": "Commercial",
    "legal": "Legal",
}


@dataclass(frozen=True)
class CatalogSection:
    number: str
    title: str
    level: int
    include: str  # core | conditional
    when: str
    triggers: tuple[str, ...]
    codes: tuple[str, ...]
    owners: tuple[str, ...]
    source: str
    evidence: str
    removal: str | None = None
    keyword_trigger: dict[str, Any] | None = None

    @property
    def parent(self) -> str | None:
        if self.number.startswith("App") or "." not in self.number:
            return None
        return self.number.rsplit(".", 1)[0]

    @property
    def is_appendix(self) -> bool:
        return self.number.startswith("App")


@dataclass(frozen=True)
class Catalog:
    id: str
    version: int
    name: str
    proposal_type: str
    groups: dict[str, str]
    codes: dict[str, str]  # code -> subject, in legend order
    primary: dict[str, str | None]
    sections: tuple[CatalogSection, ...]
    _by_number: dict[str, CatalogSection] = field(default_factory=dict, compare=False, repr=False)

    def section(self, number: str) -> CatalogSection | None:
        return self._by_number.get(number)

    def normalise(self, code: str | None) -> str:
        """A valid master code for raw model or user input; anything unknown is held as U1 (rule 7)."""
        c = re.sub(r"\s+", "", (code or "")).upper()
        if not c:
            return UNMAPPED
        if c in self.codes:
            return c
        while "." in c:  # a finer sub-topic the legend does not list (e.g. "H10.2") keeps its parent subject
            c = c.rsplit(".", 1)[0]
            if c in self.codes:
                return c
        return UNMAPPED

    def answering_section(self, code: str) -> str | None:
        c = code
        while True:
            if c in self.primary:
                return self.primary[c]
            if "." not in c:
                return None
            c = c.rsplit(".", 1)[0]

    def code_matches(self, tag: str, trigger: str) -> bool:
        return tag == trigger or tag.startswith(trigger + ".")

    def asset(self, name: str) -> bytes:
        return (resources.files(_PKG) / "assets" / self.id.replace("-", "_") / name).read_bytes()


def _section(raw: dict[str, Any]) -> CatalogSection:
    return CatalogSection(
        number=raw["number"],
        title=raw["title"],
        level=int(raw["level"]),
        include=raw["include"],
        when=raw.get("when", ""),
        triggers=tuple(raw.get("triggers") or ()),
        codes=tuple(raw.get("codes") or ()),
        owners=tuple(raw.get("owners") or ()),
        source=raw.get("source", ""),
        evidence=raw.get("evidence", ""),
        removal=raw.get("removal"),
        keyword_trigger=raw.get("keywordTrigger"),
    )


@lru_cache(maxsize=8)
def load(catalog_id: str) -> Catalog:
    name = CATALOGS.get(catalog_id)
    if name is None:
        raise KeyError(catalog_id)
    raw = json.loads((resources.files(_PKG) / "catalog" / name).read_text(encoding="utf-8"))
    sections = tuple(_section(s) for s in raw["sections"])
    cat = Catalog(
        id=raw["id"],
        version=int(raw["version"]),
        name=raw["name"],
        proposal_type=raw["proposalType"],
        groups=dict(raw["groups"]),
        codes={c["code"]: c["subject"] for c in raw["codes"]},
        primary=dict(raw["primary"]),
        sections=sections,
    )
    cat._by_number.update({s.number: s for s in sections})
    return cat


def for_type_codes(type_codes: set[str] | frozenset[str]) -> Catalog | None:
    for code, catalog_id in PROPOSAL_TYPE_CATALOG.items():
        if code in type_codes:
            return load(catalog_id)
    return None


def for_rfp(db: Any, rfp: Any) -> Catalog | None:
    """The catalogue for an RFP's proposal types (DES-TMS today), or None."""
    from yrfp.rfps import proposal_types

    return for_type_codes({pt.code for pt, _ in proposal_types.types_for_rfps(db, [rfp.id])[rfp.id]})


def trigger_rules(cat: Catalog) -> dict[str, list[str]]:
    """Code -> the client's 'when' rule of each conditional section that code switches on."""
    out: dict[str, list[str]] = {}
    for s in cat.sections:
        if s.include != "conditional" or not s.when:
            continue
        for code in s.triggers:
            out.setdefault(code, []).append(f"{s.number} {s.title}: {s.when}")
    return out


CODING_RULES = (
    "How to code (the codes decide which conditional proposal sections exist, so be consistent):\n"
    "- Code a clause by what the bidder must supply, do or answer, not by the chapter it sits in. A functional "
    "requirement in a background, scope or appendix chapter still takes its function code (e.g. D codes).\n"
    "- A code marked 'switches on' must only be used when the clause itself meets that section's condition. "
    "Do not use it for a clause that merely mentions the topic, forbids it, or describes the bid procedure.\n"
    "- A ban or limit (e.g. 'no deviations or assumptions are allowed') is coded by the rule it sets (A1 or A4), "
    "never as the thing it forbids: A4.3 is only for clarifications or technical queries actually exchanged.\n"
    "- The same clause wording always gets the same code."
)


def codes_prompt(cat: Catalog) -> str:
    """The master-code legend as prompt text (one line per code, with the client's trigger rule for codes that
    switch a conditional section on), followed by the coding rules; for extraction and tagging."""
    rules = trigger_rules(cat)
    lines = [f"{g} = {name}" for g, name in cat.groups.items() if g != "R"]
    lines.append("Codes:")
    for c, subject in cat.codes.items():
        if c.startswith("R"):
            continue
        line = f"{c}: {subject}"
        if c in rules:
            line += " [switches on " + "; ".join(rules[c]) + "]"
        lines.append(line)
    return "\n".join(lines) + "\n" + CODING_RULES
