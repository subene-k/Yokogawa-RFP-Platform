"""RFP status state machine (deterministic; never decided by AI).

Statuses follow Emplay (new, extracting, extracted, drafting, in_progress, in_review, approved, submitted).
Most transitions are made by the system as work progresses (extraction in Phase 3, drafting and review in
Phases 4-7). Users may only make the transitions listed in USER_TRANSITIONS.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from yrfp.core.errors import Conflict

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from yrfp.models import Rfp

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


# Section statuses that need no further review work (informational rows are acknowledged, instructions confirmed).
REVIEW_DONE = frozenset({"approved", "acknowledged", "confirmed"})
# RFP statuses the review roll-up may change; new / extracting belong to extraction, submitted to the user.
ROLL_UP_FROM = frozenset({"extracted", "drafting", "in_progress", "in_review", "approved"})


def roll_up_review_status(db: Session, rfp: Rfp) -> None:
    """Phase 10 (D-105): the RFP follows its sections' review state, so an approved RFP can be marked as submitted.

    All answerable sections done (at least one approved) -> approved; any answer awaiting review -> in_review;
    otherwise in_progress. Never moves an RFP out of extracting or submitted, nor out of new while its tender
    file awaits extraction.
    """
    from sqlalchemy import select

    from yrfp.models import RfpFile, Section

    db.flush()  # the caller's section change must be visible to the query below (sessions do not autoflush)
    if rfp.status == "new":
        # An RFP built by hand (no tender file, so no extraction will run) follows its sections too.
        has_files = db.execute(
            select(RfpFile.id).where(RfpFile.rfp_id == rfp.id, RfpFile.removed_at.is_(None)).limit(1)
        ).first()
        if has_files:
            return
    elif rfp.status not in ROLL_UP_FROM:
        return
    statuses = list(
        db.execute(
            select(Section.status).where(
                Section.rfp_id == rfp.id, Section.deleted_at.is_(None), Section.status.is_not(None)
            )
        ).scalars()
    )
    if not statuses:
        return
    if all(s in REVIEW_DONE for s in statuses) and "approved" in statuses:
        target = "approved"
    elif "submitted" in statuses:
        target = "in_review"
    else:
        target = "in_progress"
    rfp.status = target  # system roll-up: the intermediate steps of TRANSITIONS are implied
