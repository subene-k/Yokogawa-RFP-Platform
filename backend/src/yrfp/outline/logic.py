"""Outline computation (Phase 12): pure functions, no database.

Rules of the client's Master Proposal TOC:
1. Core sections always appear; conditional sections appear only when a tender requirement carries a trigger code.
2. Tender rules can remove a core section (2.9 when assumptions or deviations are forbidden).
3. 2.4 functional sub-sections follow the tender's order; numbering closes up when a section is left out.
4. Each requirement is answered in the one section its master code maps to, under its original clause number.
5. A requirement that fits no section is held as unmapped (U1/U2) for review, never forced into the nearest one.
People can override any automatic decision (include / exclude with a reason, order, buyer chapters).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from yrfp.outline.catalog import OUT_OF_SCOPE, REVIEW_CODES, Catalog, CatalogSection

FUNCTIONAL_PARENT = "2.4"


@dataclass
class Tag:
    """One tender requirement (leaf) as the outline sees it."""

    id: uuid.UUID
    clause: str  # original clause number (or path when the clause has none)
    name: str
    text: str
    code: str  # normalised master code
    ordinal: int  # document order
    file_id: uuid.UUID | None = None
    node_role: str = "requirement"


@dataclass
class Rules:
    deviations_allowed: bool | None = None  # None = not decided: treated as allowed until confirmed
    assumptions_allowed: bool | None = None
    separate_commercial: bool = False
    buyer_structure: bool = False

    @classmethod
    def from_json(cls, raw: dict[str, Any] | None) -> Rules:
        raw = raw or {}
        return cls(
            deviations_allowed=raw.get("deviationsAllowed"),
            assumptions_allowed=raw.get("assumptionsAllowed"),
            separate_commercial=bool(raw.get("separateCommercial")),
            buyer_structure=bool(raw.get("buyerStructure")),
        )

    @property
    def deviations_forbidden(self) -> bool:
        return self.deviations_allowed is False

    @property
    def assumptions_forbidden(self) -> bool:
        return self.assumptions_allowed is False


@dataclass
class Entry:
    key: str  # catalogue number, or "buyer:<id>" for a buyer chapter
    number: str  # display number after closing up
    title: str
    level: int
    kind: str  # core | conditional | buyer
    included: bool
    reason: str
    auto_included: bool
    overridden: bool
    owners: list[str]
    owner_user_id: str | None
    codes: list[str]
    requirement_ids: list[uuid.UUID] = field(default_factory=list)
    context_ids: list[uuid.UUID] = field(default_factory=list)  # informational clauses: drafting context only
    trigger_clauses: list[str] = field(default_factory=list)
    volume: str = "main"  # main | commercial
    variant: str | None = None  # 1.4: "A" (tender criteria) or "B" (standard statement)
    parent: str | None = None


@dataclass
class Outline:
    entries: list[Entry]
    unmapped: list[Tag]  # U1 / U2: held for review
    out_of_scope: list[Tag]  # U3
    compliance_only: list[Tag]  # answered in the compliance table only (instructions, site conditions)
    unplaced: list[tuple[Tag, str]]  # mapped to a section that was excluded

    def entry(self, key: str) -> Entry | None:
        return next((e for e in self.entries if e.key == key), None)

    @property
    def included(self) -> list[Entry]:
        return [e for e in self.entries if e.included]

    def number_of(self, key: str | None) -> str | None:
        e = self.entry(key) if key else None
        return e.number if e and e.included else None


def _triggered(cat: Catalog, sec: CatalogSection, tags: list[Tag]) -> list[Tag]:
    tags = [t for t in tags if t.node_role != "informational"]  # background text does not switch a section on
    hits = [t for t in tags if any(cat.code_matches(t.code, trig) for trig in sec.triggers)]
    kw = sec.keyword_trigger
    if kw:
        pat = re.compile(kw.get("pattern", ""), re.IGNORECASE)
        codes = kw.get("codes") or []
        hits += [
            t
            for t in tags
            if any(cat.code_matches(t.code, c) for c in codes) and pat.search(f"{t.name} {t.text}") and t not in hits
        ]
    return sorted(hits, key=lambda t: t.ordinal)


def _removal_reason(sec: CatalogSection, rules: Rules) -> str | None:
    if sec.removal == "assumptions_or_deviations_forbidden" and (
        rules.assumptions_forbidden or rules.deviations_forbidden
    ):
        what = "assumptions" if rules.assumptions_forbidden else "deviations"
        return f"Removed: the tender forbids {what}; raise assumptions as pre-bid queries instead."
    return None


def build(
    cat: Catalog,
    tags: list[Tag],
    rules: Rules,
    overrides: dict[str, dict[str, Any]] | None = None,
    order: list[str] | None = None,
    buyer_chapters: list[dict[str, Any]] | None = None,
) -> Outline:
    overrides = overrides or {}
    entries: dict[str, Entry] = {}
    for sec in cat.sections:
        trig = _triggered(cat, sec, tags) if sec.include == "conditional" else []
        if sec.include == "core":
            removal = _removal_reason(sec, rules)
            auto, reason = (False, removal) if removal else (True, "Core: always included.")
        elif trig:
            first = trig[0]
            auto = True
            reason = f"Triggered by clause {first.clause} ({first.code})" + (
                f" and {len(trig) - 1} more" if len(trig) > 1 else ""
            )
        else:
            auto, reason = (
                False,
                "Not triggered: the tender has no " + (", ".join(sec.triggers) or "matching") + " requirement.",
            )
        ov = overrides.get(sec.number) or {}
        included = auto
        overridden = False
        if ov.get("include") is not None and bool(ov["include"]) != auto:
            included, overridden = bool(ov["include"]), True
            reason = (
                ("Included" if included else "Excluded")
                + " by "
                + (ov.get("by") or "a user")
                + (f": {ov['reason']}" if ov.get("reason") else ".")
            )
        volume = (
            "commercial"
            if (rules.separate_commercial and (sec.number == "6" or sec.number.startswith("6.")))
            else "main"
        )
        entries[sec.number] = Entry(
            key=sec.number,
            number=sec.number,
            title=ov.get("title") or sec.title,
            level=sec.level,
            kind=sec.include,
            included=included,
            reason=reason,
            auto_included=auto,
            overridden=overridden,
            owners=list(sec.owners),
            owner_user_id=ov.get("ownerId"),
            codes=list(sec.codes),
            trigger_clauses=[t.clause for t in trig][:20],
            volume=volume,
            parent=sec.parent,
        )
    # a section cannot appear without its parent
    for e in entries.values():
        p = entries.get(e.parent) if e.parent else None
        if p is not None and not p.included and e.included:
            e.included, e.reason = False, f"Excluded with its parent section {p.key}."

    unmapped: list[Tag] = []
    out_of_scope: list[Tag] = []
    compliance_only: list[Tag] = []
    unplaced: list[tuple[Tag, str]] = []
    for t in sorted(tags, key=lambda t: t.ordinal):
        if t.code in REVIEW_CODES:
            unmapped.append(t)
            continue
        if t.code == OUT_OF_SCOPE:
            out_of_scope.append(t)
            continue
        target = cat.answering_section(t.code)
        if target is None:
            compliance_only.append(t)
            continue
        found = entries.get(target)
        if found is None or not found.included:
            unplaced.append((t, target))
            continue
        (found.context_ids if t.node_role == "informational" else found.requirement_ids).append(t.id)

    one4 = entries.get("1.4")
    if one4 is not None:
        stated = [
            t
            for t in tags
            if t.node_role != "informational" and any(cat.code_matches(t.code, c) for c in ("A2", "A6.1", "A6.2"))
        ]
        one4.variant = "A" if stated else "B"

    ordered = _order(cat, entries, tags, order or [], buyer_chapters or [])
    _renumber(ordered)
    return Outline(ordered, unmapped, out_of_scope, compliance_only, unplaced)


def _order(
    cat: Catalog,
    entries: dict[str, Entry],
    tags: list[Tag],
    order: list[str],
    buyer_chapters: list[dict[str, Any]],
) -> list[Entry]:
    seq = [entries[s.number] for s in cat.sections]
    # 2.4.x follow the tender's order of first appearance; untouched (core) areas keep catalogue order after them
    first_seen: dict[str, int] = {}
    by_id = {t.id: t for t in tags}
    for e in seq:
        if e.parent == FUNCTIONAL_PARENT and e.requirement_ids:
            first_seen[e.key] = min(by_id[i].ordinal for i in e.requirement_ids)
    funcs = [e for e in seq if e.parent == FUNCTIONAL_PARENT]
    if funcs:
        start = seq.index(funcs[0])
        funcs_sorted = sorted(funcs, key=lambda e: (e.key not in first_seen, first_seen.get(e.key, 0), seq.index(e)))
        seq[start : start + len(funcs)] = funcs_sorted
    for ch in buyer_chapters:
        key = f"buyer:{ch.get('id') or ch.get('title')}"
        entry = Entry(
            key=key,
            number=key,
            title=str(ch.get("title") or "Buyer chapter"),
            level=int(ch.get("level") or 1),
            kind="buyer",
            included=True,
            reason="Buyer-prescribed chapter.",
            auto_included=True,
            overridden=False,
            owners=["proposal_manager"],
            owner_user_id=ch.get("ownerId"),
            codes=[],
            parent=None,
        )
        after = ch.get("after")
        idx = next((i for i, e in enumerate(seq) if e.key == after), None)
        if idx is not None:
            # after the whole subtree of 'after'
            j = idx + 1
            while j < len(seq) and _is_descendant(seq[j].key, after):
                j += 1
            seq.insert(j, entry)
        else:
            seq.append(entry)
    if order:
        rank = {k: i for i, k in enumerate(order)}
        top = [e for e in seq if e.level == 1]
        # manual order applies to chapters (level 1); a chapter's subtree moves with it
        blocks: list[list[Entry]] = []
        for e in seq:
            if e.level == 1 or not blocks:
                blocks.append([e])
            else:
                blocks[-1].append(e)
        blocks.sort(key=lambda b: rank.get(b[0].key, len(rank) + top.index(b[0]) if b[0] in top else len(rank)))
        seq = [e for b in blocks for e in b]
    return seq


def _is_descendant(key: str, ancestor: str | None) -> bool:
    return bool(ancestor) and key.startswith(f"{ancestor}.")


def _renumber(seq: list[Entry]) -> None:
    """Close up the numbering over included entries: chapters 1..n, appendices A..; buyer chapters keep a label."""
    chapter = 0
    appendix = 0
    counters: list[int] = []
    for e in seq:
        if not e.included:
            e.number = ""
            continue
        if e.kind == "buyer":
            chapter += 1
            counters = [chapter]
            e.number = str(chapter)
            continue
        if e.key.startswith("App"):
            appendix += 1
            e.number = f"App. {chr(ord('A') + appendix - 1)}"
            counters = []
            continue
        lvl = e.level
        if lvl == 1:
            chapter += 1
            counters = [chapter]
        else:
            counters = counters[:lvl]
            while len(counters) < lvl:
                counters.append(0)
            counters[lvl - 1] += 1
        e.number = ".".join(str(c) for c in counters[:lvl])
