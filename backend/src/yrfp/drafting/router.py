"""AI drafting, refinement, library matches, publish-to-library, bulk drafting and response guidelines (Phase 5).

Who may do what (server-side):
* Draft / refine / use a library passage: same as writing an answer (``edit_sections`` AND RFP manager or section
  owner / contributor), on a leaf that takes a written answer, RFP not archived.
* Library matches: anyone who can see the section; only content of the RFP's domains the caller belongs to + SHARED.
* Bulk draft (start / pause / resume): RFP owner or ``manage_rfps``.
* Publish an approved answer to the library: RFP manager or ``manage_library``; lands as a library *draft*.
* Response guidelines: read by anyone who can see the RFP; changed by the RFP manager.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import select

from yrfp.ai.client import AiError, AiUnavailable, EmbedRequest, get_ai_client
from yrfp.audit import service as audit
from yrfp.auth.deps import AppSettings, CurrentPrincipal, DbSession
from yrfp.core.db import utcnow
from yrfp.core.errors import AppError, Conflict, Forbidden, NotFound
from yrfp.core.schemas import ApiModel
from yrfp.drafting import service as drafting
from yrfp.library import search as lib_search
from yrfp.library.schemas import GuidelineIn, GuidelineOut, LibraryItemOut
from yrfp.library.service import _outs as library_outs
from yrfp.models import BusinessDomain, DraftRun, LibraryItem, LibraryItemProposalType, Rfp, RfpGuideline, Section, User
from yrfp.requirements import service as req
from yrfp.requirements.schemas import SectionDetail
from yrfp.rfps import access
from yrfp.rfps import proposal_types as ptypes
from yrfp.rfps.schemas import UserBrief
from yrfp.summary import processing

section_router = APIRouter(prefix="/sections", tags=["drafting"])
rfp_router = APIRouter(prefix="/rfps", tags=["drafting"])


class RefineIn(ApiModel):
    instruction: str = Field(min_length=3, max_length=2000)


class MatchOut(ApiModel):
    chunk_id: str
    item_id: str
    item_name: str
    kind: str
    page_from: int | None
    snippet: str
    score: float
    is_shared: bool


class SeedIn(ApiModel):
    chunk_id: str


class PublishIn(ApiModel):
    name: str | None = Field(default=None, max_length=300)


class BulkDraftIn(ApiModel):
    section_ids: list[str] = Field(default_factory=list, max_length=2000)


class DraftRunOut(ApiModel):
    id: str
    status: str
    total: int
    done: int
    failed: int
    created_at: datetime
    updated_at: datetime
    # Why the most recent failed section failed (shown on the progress bar; each section shows its own reason).
    last_error: str | None = None
    # A "running" run that has not moved for STALL_AFTER: its worker was lost (e.g. a restart during a deploy).
    stalled: bool = False


# Groups of sections take a minute or two; a run with no progress for this long has no worker behind it.
STALL_AFTER = timedelta(minutes=15)


def _run_out(r: DraftRun, db: DbSession | None = None) -> DraftRunOut:
    last_error = None
    if db is not None and r.status == "paused":
        # Paused by an account-wide error (e.g. no AI credit): the reason sits on a section still to be drafted.
        waiting = [uuid.UUID(x) for x in r.section_ids if x not in r.done_ids and x not in r.failed_ids]
        if waiting:
            last_error = db.execute(
                select(Section.draft_error).where(Section.id.in_(waiting), Section.draft_error.is_not(None)).limit(1)
            ).scalar_one_or_none()
    if db is not None and r.failed_ids and last_error is None:
        s = db.get(Section, uuid.UUID(r.failed_ids[-1]))
        last_error = (s.draft_error or None) if s is not None else None
    return DraftRunOut(
        last_error=last_error,
        stalled=r.status == "running" and r.updated_at < utcnow() - STALL_AFTER,
        id=str(r.id),
        status=r.status,
        total=len(r.section_ids),
        done=len(r.done_ids),
        failed=len(r.failed_ids),
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


def _respondable(db: DbSession, principal: CurrentPrincipal, sid: uuid.UUID) -> tuple[Section, Rfp]:
    s, rfp = req._section(db, principal, sid, lock=True)
    req._require_worker(db, principal, rfp, s, "edit_sections")
    if s.node_kind != "leaf" or s.node_role not in req.RESPONDABLE:
        raise Conflict("This section does not take a written response.", code="no_response_needed")
    if s.status in ("queued", "generating"):
        raise Conflict("A draft is already being generated for this section.", code="draft_running")
    return s, rfp


def _detail(db: DbSession, principal: CurrentPrincipal, sid: uuid.UUID, ai_enabled: bool) -> SectionDetail:
    d = req.section_detail(db, principal, sid)
    d.ai_enabled = ai_enabled
    return d


@section_router.post("/{section_id}/draft", response_model=SectionDetail, status_code=202)
def draft(section_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> SectionDetail:
    """Draft (or regenerate) an answer from approved library content. Runs in the worker; the section shows
    "Queued" / "Generating" until the new version is saved."""
    if not settings.ai_enabled:
        raise AppError("AI features are switched off for this deployment.", code="ai_disabled")
    s, _rfp = _respondable(db, principal, section_id)
    _queue(db, principal, s, None)
    return _detail(db, principal, section_id, settings.ai_enabled)


@section_router.post("/{section_id}/refine", response_model=SectionDetail, status_code=202)
def refine(
    section_id: uuid.UUID, body: RefineIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> SectionDetail:
    """Ask AI to refine, expand or rephrase the current answer; the result is a new version."""
    if not settings.ai_enabled:
        raise AppError("AI features are switched off for this deployment.", code="ai_disabled")
    s, _rfp = _respondable(db, principal, section_id)
    if req._current(db, s.id) is None:
        raise Conflict("There is no answer to refine yet. Draft or write one first.", code="nothing_to_refine")
    _queue(db, principal, s, body.instruction)
    return _detail(db, principal, section_id, settings.ai_enabled)


def _queue(db: DbSession, principal: CurrentPrincipal, s: Section, instruction: str | None) -> None:
    previous = s.status
    s.status, s.draft_error = "queued", None
    db.commit()
    processing.schedule_section_draft(
        db,
        tenant_id=principal.tenant_id,
        section_id=s.id,
        user_id=principal.user_id,
        domains=[str(d) for d in principal.domain_ids],
        instruction=instruction,
        previous_status=previous,
    )


@section_router.get("/{section_id}/library-matches", response_model=list[MatchOut])
def library_matches(
    section_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    k: Annotated[int, Query(ge=1, le=10)] = 3,
) -> list[MatchOut]:
    """Relevant approved library content (past answers first) for this requirement (Emplay "Relevant Library
    Answers"). Keyword-only when AI is switched off."""
    s, rfp = req._section(db, principal, section_id)
    domains, types = drafting.retrieval_scope(db, principal.domain_ids, rfp)
    query = drafting.section_query(db, s)
    vec = None
    if settings.ai_enabled:
        try:
            vec = (
                get_ai_client(settings)
                .embed(
                    db,
                    EmbedRequest(
                        texts=[query[:4000]],
                        purpose="query",
                        tenant_id=rfp.tenant_id,
                        user_id=principal.user_id,
                        rfp_id=rfp.id,
                    ),
                )
                .vectors[0]
            )
        except (AiError, AiUnavailable):
            vec = None
    hits = lib_search.search(
        db,
        tenant_id=rfp.tenant_id,
        domain_ids=domains,
        query=query,
        query_vector=vec,
        k=k * 3,
        approved_only=True,
        proposal_type_ids=types,
        per_item=1,
    )
    kinds = {
        i.id: i.kind
        for i in db.execute(select(LibraryItem).where(LibraryItem.id.in_([h.item_id for h in hits]))).scalars()
    }
    hits.sort(key=lambda h: (kinds.get(h.item_id) != "answer", -h.score))
    db.commit()
    return [
        MatchOut(
            chunk_id=str(h.chunk_id),
            item_id=str(h.item_id),
            item_name=h.item_name,
            kind=kinds.get(h.item_id, "document"),
            page_from=h.page_from,
            snippet=h.text[:800],
            score=round(h.score, 5),
            is_shared=h.is_shared,
        )
        for h in hits[:k]
    ]


@section_router.post("/{section_id}/responses/from-library", response_model=SectionDetail, status_code=201)
def from_library(
    section_id: uuid.UUID, body: SeedIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> SectionDetail:
    """Use a library passage as the starting point (new, cited version; origin "library_seed")."""
    s, rfp = _respondable(db, principal, section_id)
    domains, types = drafting.retrieval_scope(db, principal.domain_ids, rfp)
    cid = req._uuid(body.chunk_id, "passage")
    if cid not in set(drafting._still_allowed(db, [cid], s.tenant_id, domains, types)):
        raise NotFound()
    from yrfp.models import LibraryChunk

    ch = db.get(LibraryChunk, cid)
    item = db.get(LibraryItem, ch.item_id) if ch else None
    if ch is None or item is None:
        raise NotFound()
    hit = lib_search.Hit(
        ch.id,
        item.id,
        item.name,
        ch.page_from,
        ch.page_to,
        ch.heading,
        ch.text,
        0.0,
        ch.business_domain_id,
        ch.is_shared,
    )
    resp = drafting.library_seed(db, section_id=s.id, user_id=principal.user_id, hit=hit)
    req._audit(
        db, principal, rfp, "section.library_seed", s.id, after={"version": resp.version_no, "item": str(item.id)}
    )
    db.commit()
    return _detail(db, principal, section_id, settings.ai_enabled)


@section_router.post("/{section_id}/publish", response_model=LibraryItemOut, status_code=201)
def publish(
    section_id: uuid.UUID, body: PublishIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> LibraryItemOut:
    """Publish an approved answer to the Content Library as a draft item for curation."""
    s, rfp = req._section(db, principal, section_id)
    access.require_not_archived(rfp)
    if not (access.can_manage(principal, rfp) or principal.can("manage_library")):
        raise Forbidden(
            "Only the RFP owner, an RFP manager or a library curator can publish answers.", code="cannot_publish"
        )
    if s.status != "approved" or s.needs_reapproval:
        raise Conflict("Only an approved answer can be published to the library.", code="not_approved")
    current = req._current(db, s.id)
    assert current is not None
    candidates = [d for d in [rfp.business_domain_id, *ptypes.rfp_domain_ids(db, rfp)] if principal.has_domain(d)]
    if not candidates:
        raise Forbidden("You are not a member of this RFP's business domains.", code="domain_not_allowed")
    domain_id = candidates[0]
    item = LibraryItem(
        tenant_id=rfp.tenant_id,
        business_domain_id=domain_id,
        name=(body.name or f"{s.path} {s.name}")[:300],
        kind="answer",
        source="rfp_publish",
        folder=f"Published answers/{rfp.title[:200]}",
        body_text=current.body_text,
        source_rfp_id=rfp.id,
        source_section_id=s.id,
        created_by=principal.user_id,
        notes=f"Published from RFP '{rfp.title}', section {s.path} (answer v{current.version_no}).",
    )
    db.add(item)
    db.flush()
    item.root_id = item.id
    for t in drafting.type_codes(db, rfp, domain_id):
        db.add(LibraryItemProposalType(item_id=item.id, proposal_type_id=t.id, source="human"))
    audit.record(
        db,
        tenant_id=rfp.tenant_id,
        actor=principal,
        action="library.publish_answer",
        entity_type="library_item",
        entity_id=item.id,
        business_domain_id=domain_id,
        after={"rfp": str(rfp.id), "section": str(s.id)},
    )
    db.commit()
    processing.schedule_library_index(db, tenant_id=rfp.tenant_id, item_id=item.id, user_id=principal.user_id)
    db.expire_all()
    fresh = db.get(LibraryItem, item.id)
    assert fresh is not None
    return library_outs(db, [fresh])[0]


# ---------------------------------------------------------------------------------------------- bulk draft


@rfp_router.post("/{rfp_id}/bulk-draft", response_model=DraftRunOut, status_code=202)
def bulk_draft(
    rfp_id: uuid.UUID, body: BulkDraftIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> DraftRunOut:
    """Draft all pending answerable sections (or the given ones), one after another; pausable."""
    rfp = access.get_visible_rfp(db, principal, rfp_id, for_update=True)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    if not settings.ai_enabled:
        raise AppError("AI features are switched off for this deployment.", code="ai_disabled")
    running = db.execute(
        select(DraftRun).where(DraftRun.rfp_id == rfp.id, DraftRun.status.in_(("running", "paused")))
    ).scalar_one_or_none()
    if running is not None:
        raise Conflict("Bulk drafting is already running or paused for this RFP.", code="bulk_draft_running")
    stmt = select(Section).where(
        Section.rfp_id == rfp.id,
        Section.deleted_at.is_(None),
        Section.node_kind == "leaf",
        Section.node_role.in_(req.RESPONDABLE),
    )
    if body.section_ids:
        stmt = stmt.where(Section.id.in_([req._uuid(x, "section") for x in body.section_ids]))
    else:
        stmt = stmt.where(Section.status.in_(("pending", "failed")))
    sections = list(db.execute(stmt.order_by(Section.depth, Section.ordinal)).scalars())
    sections = [x for x in sections if x.status not in ("queued", "generating")]
    if not sections:
        raise Conflict("There are no pending sections to draft.", code="nothing_to_draft")
    run = DraftRun(rfp_id=rfp.id, section_ids=[str(x.id) for x in sections], created_by=principal.user_id)
    db.add(run)
    for x in sections:
        x.status, x.draft_error = "queued", None
    audit.record(
        db,
        tenant_id=rfp.tenant_id,
        actor=principal,
        action="rfp.bulk_draft_started",
        entity_type="rfp",
        entity_id=rfp.id,
        business_domain_id=rfp.business_domain_id,
        after={"sections": len(sections)},
    )
    db.commit()
    processing.schedule_bulk_draft(
        db,
        tenant_id=rfp.tenant_id,
        run_id=run.id,
        user_id=principal.user_id,
        domains=[str(d) for d in principal.domain_ids],
    )
    db.expire_all()
    fresh = db.get(DraftRun, run.id)
    assert fresh is not None
    return _run_out(fresh, db)


@rfp_router.get("/{rfp_id}/bulk-draft/latest", response_model=DraftRunOut | None)
def latest_bulk_draft(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> DraftRunOut | None:
    access.get_visible_rfp(db, principal, rfp_id)
    run = db.execute(
        select(DraftRun).where(DraftRun.rfp_id == rfp_id).order_by(DraftRun.created_at.desc()).limit(1)
    ).scalar_one_or_none()
    return _run_out(run, db) if run else None


@rfp_router.post("/{rfp_id}/bulk-draft/{run_id}/{action}", response_model=DraftRunOut)
def control_bulk_draft(
    rfp_id: uuid.UUID, run_id: uuid.UUID, action: str, principal: CurrentPrincipal, db: DbSession
) -> DraftRunOut:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    access.require_manage(principal, rfp)
    run = db.get(DraftRun, run_id)
    if run is None or run.rfp_id != rfp.id:
        raise NotFound()
    remaining = [x for x in run.section_ids if x not in run.done_ids and x not in run.failed_ids]
    if (action == "pause" and run.status == "running") or (action == "cancel" and run.status in ("running", "paused")):
        # Cancel ends the run for good (e.g. one stalled by a lost worker, or one drafted against requirements a
        # re-extraction has since changed) so a fresh "Draft all" can start; the worker stops after its group.
        run.status = "paused" if action == "pause" else "cancelled"
        for sec in db.execute(select(Section).where(Section.id.in_([uuid.UUID(x) for x in remaining]))).scalars():
            # A lost worker can leave a section "generating" forever; cancel frees it too.
            if sec.status == "queued" or (action == "cancel" and sec.status == "generating"):
                sec.status = "pending" if req._current(db, sec.id) is None else "drafted"
    elif action == "resume" and (run.status == "paused" or _run_out(run).stalled):
        # A stalled run is picked up again by a new worker task (the old one was lost).
        run.status = "running"
        for sec in db.execute(select(Section).where(Section.id.in_([uuid.UUID(x) for x in remaining]))).scalars():
            if sec.status in ("pending", "failed"):
                sec.status, sec.draft_error = "queued", None
        db.commit()
        processing.schedule_bulk_draft(
            db,
            tenant_id=rfp.tenant_id,
            run_id=run.id,
            user_id=principal.user_id,
            domains=[str(d) for d in principal.domain_ids],
        )
    elif action not in ("pause", "resume", "cancel"):
        raise NotFound()
    else:
        raise Conflict(f"Bulk drafting is {run.status}.", code="invalid_run_state")
    audit.record(
        db,
        tenant_id=rfp.tenant_id,
        actor=principal,
        action=f"rfp.bulk_draft_{action}",
        entity_type="rfp",
        entity_id=rfp.id,
        business_domain_id=rfp.business_domain_id,
    )
    db.commit()
    db.expire_all()
    fresh = db.get(DraftRun, run_id)
    assert fresh is not None
    return _run_out(fresh, db)


# ---------------------------------------------------------------------------------------------- guidelines


def _guideline_out(db: DbSession, g: RfpGuideline | None, can_edit: bool) -> GuidelineOut:
    u = db.get(User, g.updated_by) if g and g.updated_by else None
    return GuidelineOut(
        text=g.text if g else "",
        version=g.version if g else 0,
        source=g.source if g else "custom",
        updated_at=g.updated_at if g else None,
        updated_by=UserBrief(id=str(u.id), display_name=u.display_name, email=u.email) if u else None,
        can_edit=can_edit,
    )


@rfp_router.get("/{rfp_id}/settings", response_model=GuidelineOut)
def get_settings_(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> GuidelineOut:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    return _guideline_out(
        db, db.get(RfpGuideline, rfp.id), access.can_manage(principal, rfp) and rfp.archived_at is None
    )


@rfp_router.put("/{rfp_id}/settings", response_model=GuidelineOut)
def put_settings(rfp_id: uuid.UUID, body: GuidelineIn, principal: CurrentPrincipal, db: DbSession) -> GuidelineOut:
    """Response guidelines (≤ 2,000 characters), injected into every later draft and refine (not retroactive)."""
    rfp = access.get_visible_rfp(db, principal, rfp_id, for_update=True)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    g = db.get(RfpGuideline, rfp.id) or RfpGuideline(rfp_id=rfp.id, version=0)
    db.add(g)
    before = g.version
    g.text, g.version, g.source, g.updated_by = body.text.strip(), (g.version or 0) + 1, "custom", principal.user_id
    audit.record(
        db,
        tenant_id=rfp.tenant_id,
        actor=principal,
        action="rfp.guidelines_updated",
        entity_type="rfp",
        entity_id=rfp.id,
        business_domain_id=rfp.business_domain_id,
        before={"version": before},
        after={"version": g.version, "chars": len(g.text)},
    )
    db.commit()
    return _guideline_out(db, g, True)


__all__ = ["BusinessDomain", "rfp_router", "section_router"]
