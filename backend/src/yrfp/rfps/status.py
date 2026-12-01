"""RFP status state machine (deterministic; never decided by AI).

Statuses follow Emplay (new, extracting, extracted, drafting, in_progress, in_review, approved, submitted).
Most transitions are made by the system as work progresses (extraction in Phase 3, drafting and review in
Phases 4-7). Users may only make the transitions listed in USER_TRANSITIONS.
"""

from __future__ import annotations

from yrfp.core.errors import Conflict

TRANSITIONS: dict[str, frozenset[str]] = {
    "new": frozenset({"extracting"}),
    # back to new if the first extraction fails; a re-extraction returns to the status it started from (Phase 4)
    "extracting": frozenset({"extracted", "new", "drafting", "in_progress"}),
    "extracted": frozenset({"drafting", "in_progress", "extracting"}),
    "drafting": frozenset({"in_progress", "extracting"}),
    "in_progress": frozenset({"drafting", "in_review", "extracting"}),
    "in_review": frozenset({"in_progress", "approved"}),
    "approved": frozenset({"in_review", "in_progress", "submitted"}),
    "submitted": frozenset({"in_progress"}),
}

# Transitions a user may request directly: mark as submitted to the buyer, or reopen a submitted RFP.
USER_TRANSITIONS: frozenset[tuple[str, str]] = frozenset({("approved", "submitted"), ("submitted", "in_progress")})

# Home tile groups (Emplay rollup). Archived RFPs are excluded from every tile.
TILE_NEW = frozenset({"new"})
TILE_IN_PROGRESS = frozenset({"extracting", "extracted", "drafting", "in_progress", "in_review"})
TILE_READY_TO_EXPORT = frozenset({"approved"})
TILE_SUBMITTED = frozenset({"submitted"})


def can_transition(current: str, target: str) -> bool:
    return target in TRANSITIONS.get(current, frozenset())


def ensure_transition(current: str, target: str, *, by_user: bool) -> None:
    if not can_transition(current, target):
        raise Conflict(f"An RFP cannot move from '{current}' to '{target}'.", code="invalid_transition")
    if by_user and (current, target) not in USER_TRANSITIONS:
        raise Conflict("This status change is made automatically by the platform.", code="system_transition")
