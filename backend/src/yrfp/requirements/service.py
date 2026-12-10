"""Requirement tree management: listing, editing, assignments, response versions, review workflow, comments.

Permission rules (enforced here, server-side; see USER_ROLES_PERMISSIONS.md section "Phase 4"):

* **See** sections, responses, comments, history: anyone who can see the RFP (``rfps.access``; joint RFPs are visible
  to either domain, team rules apply). Everything else is 404.
* **Structure** (extract / re-extract, add, edit details, change type or role, delete, restore, findings): the RFP
  owner or a user with ``manage_rfps``.
* **Assign** (assignees, target dates, bulk assign): structure rights, or the ``assign_sections`` permission.
* **Write a response / confirm an instruction**: ``edit_sections`` AND (structure rights OR assigned to the section
  as owner or contributor).
* **Submit for review**: ``submit_for_review`` AND (structure rights OR owner / contributor of the section).
* **Approve / request changes**: reviewer or owner of the section, ``approve_rfp``, or structure rights. The author
  of the current answer may review it only if they are the section owner or the RFP owner (D-045); a contributor
  always needs someone else. Request changes needs a comment.
* Archived RFPs are read-only. Every change is audited with who made it (D-037).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from yrfp.audit import service as audit
from yrfp.auth.principal import Principal
from yrfp.core.db import utcnow
from yrfp.core.errors import AppError, Conflict, Forbidden, NotFound, PreconditionFailed
from yrfp.models import (
    AuditEvent,
    ExtractionFinding,
    ExtractionRun,
    ExtractionSnapshot,
    ReviewAction,
    Rfp,
    RfpFile,
    RfpMember,
    Section,
    SectionAssignee,
    SectionComment,
    SectionResponse,
    User,
)
from yrfp.requirements import extraction
from yrfp.requirements.schemas import (
    ActivityOut,
    AncestorOut,
    AssigneeOut,
    BulkAssignIn,
    Citation,
    CommentIn,
    CommentOut,
    ExtractionOut,
    FindingOut,
    RequirementStats,
    ResponseCitationOut,
    ResponseIn,
    ResponseOut,
    ReviewOut,
    SectionCapabilities,
    SectionCreate,
    SectionDetail,
    SectionItem,
    SectionList,
    SectionUpdate,
    SnapshotOut,
)
from yrfp.rfps import access
from yrfp.rfps import proposal_types as ptypes
from yrfp.rfps.schemas import UserBrief
from yrfp.rfps.status import can_transition, roll_up_review_status


class Unprocessable(AppError):
    status_code = 422
    code = "unprocessable"
    title = "The request is missing required information"


RESPONDABLE = frozenset({"requirement", "evaluation_criteria"})
DRAFTED = frozenset({"drafted", "submitted", "approved", "changes_requested"})


# ---------------------------------------------------------------------------------------------- helpers


def _uuid(value: str | None, what: str = "id") -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise AppError(f"Invalid {what}.", code="invalid_id") from exc


def _users(db: Session, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, UserBrief]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    rows = db.execute(select(User).where(User.id.in_(wanted))).scalars()
    return {u.id: UserBrief(id=str(u.id), display_name=u.display_name, email=u.email) for u in rows}


def _section(db: Session, principal: Principal, section_id: uuid.UUID, *, lock: bool = False) -> tuple[Section, Rfp]:
    stmt = select(Section).where(Section.id == section_id, Section.deleted_at.is_(None))
    if lock:
        stmt = stmt.with_for_update()
    s = db.execute(stmt).scalar_one_or_none()
    if s is None:
        raise NotFound()
    rfp = access.get_visible_rfp(db, principal, s.rfp_id)  # 404 when the RFP is not visible
    return s, rfp


def _roles_on(db: Session, section_id: uuid.UUID, user_id: uuid.UUID) -> set[str]:
    return set(
        db.execute(
            select(SectionAssignee.role).where(
                SectionAssignee.section_id == section_id, SectionAssignee.user_id == user_id
            )
        ).scalars()
    )


def _current(db: Session, section_id: uuid.UUID) -> SectionResponse | None:
    return db.execute(
        select(SectionResponse).where(SectionResponse.section_id == section_id, SectionResponse.is_current.is_(True))
    ).scalar_one_or_none()


def can_assign(principal: Principal, rfp: Rfp) -> bool:
    return access.can_manage(principal, rfp) or principal.can("assign_sections")


def capabilities(db: Session, principal: Principal, rfp: Rfp, s: Section) -> SectionCapabilities:
    archived = rfp.archived_at is not None
    manage = access.can_manage(principal, rfp)
    roles = _roles_on(db, s.id, principal.user_id)
    worker = manage or bool(roles & {"owner", "contributor"})
    leaf = s.node_kind == "leaf"
    current = _current(db, s.id)
    reviewer = manage or principal.can("approve_rfp") or bool(roles & {"owner", "reviewer"})
    not_author = current is not None and (
        current.created_by != principal.user_id or _may_self_approve(principal, rfp, roles)
    )
    return SectionCapabilities(
        can_edit_details=not archived and manage,
        can_assign=not archived and can_assign(principal, rfp),
        can_respond=not archived and leaf and s.node_role in RESPONDABLE and principal.can("edit_sections") and worker,
        can_submit=not archived
        and leaf
        and s.status in ("drafted", "changes_requested")
        and principal.can("submit_for_review")
        and worker,
        can_review=not archived and leaf and s.status in ("drafted", "submitted") and reviewer and not_author,
        can_confirm=not archived
        and leaf
        and s.node_role == "instruction"
        and s.status == "pending"
        and principal.can("edit_sections")
        and worker,
    )


def _audit(
    db: Session,
    principal: Principal,
    rfp: Rfp,
    action: str,
    entity_id: uuid.UUID,
    *,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    entity_type: str = "section",
) -> None:
    audit.record(
        db,
        tenant_id=rfp.tenant_id,
        actor=principal,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        business_domain_id=rfp.business_domain_id,
        before=before,
        after=after,
        request_id=principal.request_id,
        ip_hash=principal.ip_hash,
    )


def _touch_rfp_in_progress(db: Session, rfp: Rfp) -> None:
    """The first answer moves an extracted RFP into 'in progress' (system transition, D-018); a reworked answer
    on an RFP in review or approved reopens its review (D-105)."""
    if rfp.status in ("extracted", "drafting") and can_transition(rfp.status, "in_progress"):
        rfp.status = "in_progress"
    elif rfp.status in ("new", "in_review", "approved"):
        roll_up_review_status(db, rfp)


# ---------------------------------------------------------------------------------------------- output


def _items(db: Session, rows: list[Section]) -> list[SectionItem]:
    ids = [r.id for r in rows]
    assignees: dict[uuid.UUID, list[SectionAssignee]] = defaultdict(list)
    counts: dict[uuid.UUID, int] = {}
    if ids:
        for a in db.execute(
            select(SectionAssignee).where(SectionAssignee.section_id.in_(ids)).order_by(SectionAssignee.assigned_at)
        ).scalars():
            assignees[a.section_id].append(a)
        counts = dict(
            db.execute(
                select(SectionResponse.section_id, func.count())
                .where(SectionResponse.section_id.in_(ids))
                .group_by(SectionResponse.section_id)
            ).all()
        )
    users = _users(db, (a.user_id for lst in assignees.values() for a in lst))
    children: dict[uuid.UUID | None, list[Section]] = defaultdict(list)
    for r in rows:
        children[r.parent_id].append(r)
    req_count: dict[uuid.UUID, int] = {}

    def count(r: Section) -> int:
        if r.id in req_count:
            return req_count[r.id]
        kids = children.get(r.id, [])
        n = sum(count(k) for k in kids) if kids else int(r.node_role in RESPONDABLE or r.node_role == "instruction")
        req_count[r.id] = n
        return n

    out = []
    for r in rows:
        out.append(
            SectionItem(
                id=str(r.id),
                parent_id=str(r.parent_id) if r.parent_id else None,
                path=r.path,
                number=r.number,
                depth=r.depth,
                ordinal=r.ordinal,
                node_kind=r.node_kind,
                node_role=r.node_role,
                node_role_overridden=r.node_role_overridden,
                name=r.name,
                requirement_text=r.requirement_text,
                required_level=r.required_level,
                response_format=r.response_format,
                section_type=r.section_type,
                section_type_overridden=r.section_type_overridden,
                status=r.status,
                needs_reapproval=r.needs_reapproval,
                confidence=r.confidence,
                target_date=r.target_date,
                source=r.source,
                citations=[Citation(**{k: c[k] for k in ("fileId", "filename", "label", "page")}) for c in r.citations],
                assignees=[
                    AssigneeOut(user=users[a.user_id], role=a.role, assigned_at=a.assigned_at)
                    for a in assignees.get(r.id, [])
                    if a.user_id in users
                ],
                changed_by_extraction=r.changed_by_extraction_at is not None,
                previous_text=r.previous_text,
                requirement_count=count(r) if r.node_kind == "group" else 0,
                responses_count=int(counts.get(r.id, 0)),
                draft_error=r.draft_error,
                master_code=r.master_code,
                master_code_source=r.master_code_source,
                master_code_reviewed=r.master_code_reviewed,
                version=r.version,
                updated_at=r.updated_at,
            )
        )
    return out


def _ordered(rows: list[Section]) -> list[Section]:
    """Depth-first document order (parents before children)."""
    children: dict[uuid.UUID | None, list[Section]] = defaultdict(list)
    for r in rows:
        children[r.parent_id].append(r)
    for lst in children.values():
        lst.sort(key=lambda r: (r.ordinal, r.created_at))
    ids = {r.id for r in rows}
    out: list[Section] = []

    def rec(parent: uuid.UUID | None) -> None:
        for r in children.get(parent, []):
            out.append(r)
            rec(r.id)

    rec(None)
    for r in rows:  # orphans (parent filtered out) at the end
        if r.parent_id and r.parent_id not in ids:
            out.append(r)
            rec(r.id)
    return out


def stats(rows: list[Section]) -> RequirementStats:
    live = rows
    leaves = [r for r in live if r.node_kind == "leaf"]
    reqs = [r for r in leaves if r.node_role in RESPONDABLE]
    instr = [r for r in leaves if r.node_role == "instruction"]
    drafted = sum(1 for r in reqs if r.status in DRAFTED)
    return RequirementStats(
        sections=len(live),
        groups=len(live) - len(leaves),
        leaves=len(leaves),
        requirements=len(reqs),
        requirements_drafted=drafted,
        requirements_approved=sum(1 for r in reqs if r.status == "approved" and not r.needs_reapproval),
        instructions=len(instr),
        instructions_confirmed=sum(1 for r in instr if r.status == "confirmed"),
        informational=sum(1 for r in leaves if r.node_role == "informational"),
        drafted_pct=round(100 * drafted / len(reqs)) if reqs else 0,
    )


def extraction_out(db: Session, principal: Principal, rfp: Rfp, ai_enabled: bool) -> ExtractionOut:
    run = db.get(ExtractionRun, rfp.id)
    snap = db.execute(
        select(ExtractionSnapshot)
        .where(
            ExtractionSnapshot.rfp_id == rfp.id,
            ExtractionSnapshot.dismissed_at.is_(None),
            ExtractionSnapshot.restored_at.is_(None),
        )
        .order_by(ExtractionSnapshot.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    findings = db.execute(
        select(func.count()).where(ExtractionFinding.rfp_id == rfp.id, ExtractionFinding.status == "open")
    ).scalar_one()
    return ExtractionOut(
        status=run.status if run else "none",
        ai_enabled=ai_enabled,
        error=run.error if run else None,
        model=run.model if run else None,
        provider=run.provider if run else None,
        stats=run.stats if run else {},
        started_at=run.started_at if run else None,
        finished_at=run.finished_at if run else None,
        open_findings=int(findings),
        snapshot=SnapshotOut(
            id=str(snap.id),
            created_at=snap.created_at,
            added=snap.data.get("added", []),
            changed=snap.data.get("changed", []),
            removed=snap.data.get("removed", []),
        )
        if snap
        else None,
        can_extract=access.can_manage(principal, rfp) and rfp.archived_at is None,
    )


# ---------------------------------------------------------------------------------------------- listing


def list_sections(
    db: Session,
    principal: Principal,
    rfp_id: uuid.UUID,
    ai_enabled: bool,
    *,
    preset: str = "all",
    node_role: list[str] | None = None,
    status: list[str] | None = None,
    assignee: str | None = None,
    section_type: list[str] | None = None,
    q: str | None = None,
) -> SectionList:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    rows = list(db.execute(select(Section).where(Section.rfp_id == rfp.id, Section.deleted_at.is_(None))).scalars())
    rows = _ordered(rows)
    all_stats = stats(rows)
    mine: set[uuid.UUID] = set()
    if preset == "my_open" or assignee:
        target = principal.user_id if assignee in (None, "me") else None
        if assignee not in (None, "me", "none"):
            target = _uuid(assignee, "assignee")
        assigned = defaultdict(set)
        for sid, uid in db.execute(
            select(SectionAssignee.section_id, SectionAssignee.user_id)
            .join(Section, Section.id == SectionAssignee.section_id)
            .where(Section.rfp_id == rfp.id)
        ).all():
            assigned[sid].add(uid)
        if assignee == "none":
            mine = {r.id for r in rows if not assigned.get(r.id)}
        else:
            mine = {sid for sid, users in assigned.items() if target in users}

    def keep(r: Section) -> bool:
        if r.node_kind == "group":
            return False
        if preset == "my_open" and (r.id not in mine or r.status in ("approved", "acknowledged", "confirmed")):
            return False
        if preset == "submitted" and r.status != "submitted":
            return False
        if preset == "approved" and r.status != "approved":
            return False
        if node_role and r.node_role not in node_role:
            return False
        if status and (r.status or "") not in status:
            return False
        if section_type and r.section_type not in section_type:
            return False
        if assignee and preset != "my_open" and r.id not in mine:
            return False
        if q:
            needle = q.lower()
            hay = f"{r.path} {r.name} {r.requirement_text}".lower()
            if needle not in hay:
                return False
        return True

    filtering = preset != "all" or bool(node_role or status or section_type or assignee or q)
    items = _items(db, rows)
    if filtering:
        by_id = {r.id: r for r in rows}
        matched = {r.id for r in rows if keep(r)}
        visible = set(matched)
        for sid in matched:  # keep the ancestors so the tree still makes sense
            parent = by_id[sid].parent_id
            while parent and parent not in visible:
                visible.add(parent)
                parent = by_id[parent].parent_id if parent in by_id else None
        items = [i for i in items if uuid.UUID(i.id) in visible]
        for i in items:
            i.matched = uuid.UUID(i.id) in matched
    return SectionList(
        items=items,
        stats=all_stats,
        extraction=extraction_out(db, principal, rfp, ai_enabled),
        can_manage=access.can_manage(principal, rfp) and rfp.archived_at is None,
        can_assign=can_assign(principal, rfp) and rfp.archived_at is None,
    )


def section_detail(db: Session, principal: Principal, section_id: uuid.UUID) -> SectionDetail:
    s, rfp = _section(db, principal, section_id)
    ancestors: list[AncestorOut] = []
    parent_id = s.parent_id
    while parent_id:
        p = db.get(Section, parent_id)
        if p is None or p.deleted_at is not None:
            break
        ancestors.insert(0, AncestorOut(id=str(p.id), path=p.path, name=p.name))
        parent_id = p.parent_id
    responses = list(
        db.execute(
            select(SectionResponse)
            .where(SectionResponse.section_id == s.id)
            .order_by(SectionResponse.version_no.desc())
        ).scalars()
    )
    comments = list(
        db.execute(
            select(SectionComment).where(SectionComment.section_id == s.id).order_by(SectionComment.created_at)
        ).scalars()
    )
    reviews = list(
        db.execute(
            select(ReviewAction).where(ReviewAction.section_id == s.id).order_by(ReviewAction.created_at.desc())
        ).scalars()
    )
    cites: dict[uuid.UUID, list[ResponseCitationOut]] = defaultdict(list)
    if responses:
        from yrfp.models import ResponseCitation

        for c in db.execute(
            select(ResponseCitation)
            .where(ResponseCitation.response_id.in_([r.id for r in responses]))
            .order_by(ResponseCitation.paragraph, ResponseCitation.label)
        ).scalars():
            cites[c.response_id].append(
                ResponseCitationOut(
                    paragraph=c.paragraph,
                    label=c.label,
                    chunk_id=str(c.chunk_id) if c.chunk_id else None,
                    item_id=str(c.item_id) if c.item_id else None,
                    item_name=c.item_name,
                    page_from=c.page_from,
                    snippet=c.snippet,
                )
            )
    users = _users(
        db,
        [r.created_by for r in responses]
        + [c.author_id for c in comments]
        + [c.resolved_by for c in comments]
        + [r.actor_id for r in reviews],
    )
    return SectionDetail(
        section=_items(db, [s])[0],
        ancestors=ancestors,
        responses=[_response_out(r, users, cites.get(r.id)) for r in responses],
        comments=[_comment_out(c, users) for c in comments],
        reviews=[
            ReviewOut(
                id=str(r.id),
                action=r.action,
                actor=users.get(r.actor_id),
                comment=r.comment,
                response_id=str(r.response_id) if r.response_id else None,
                created_at=r.created_at,
            )
            for r in reviews
        ],
        capabilities=capabilities(db, principal, rfp, s),
        rfp_id=str(rfp.id),
        rfp_title=rfp.title,
    )


def _response_out(
    r: SectionResponse, users: dict[uuid.UUID, UserBrief], cites: list[ResponseCitationOut] | None = None
) -> ResponseOut:
    return ResponseOut(
        id=str(r.id),
        version_no=r.version_no,
        body=r.body_text,
        origin=r.origin,
        is_current=r.is_current,
        created_by=users.get(r.created_by),
        created_at=r.created_at,
        citations=cites or [],
        gaps=list(r.gaps or []),
        unsupported=list(r.unsupported or []),
        confidence=r.confidence,
        model=r.model,
        refine_instruction=r.refine_instruction,
        guideline_version=r.guideline_version,
        dropped_citations=r.dropped_citations or 0,
    )


def _comment_out(c: SectionComment, users: dict[uuid.UUID, UserBrief]) -> CommentOut:
    return CommentOut(
        id=str(c.id),
        body=c.body,
        author=users.get(c.author_id),
        response_id=str(c.response_id) if c.response_id else None,
        parent_comment_id=str(c.parent_comment_id) if c.parent_comment_id else None,
        resolved_by=users.get(c.resolved_by) if c.resolved_by else None,
        resolved_at=c.resolved_at,
        created_at=c.created_at,
    )


def activity(db: Session, principal: Principal, section_id: uuid.UUID) -> list[ActivityOut]:
    _section(db, principal, section_id)
    events = list(
        db.execute(
            select(AuditEvent)
            .where(AuditEvent.entity_type == "section", AuditEvent.entity_id == str(section_id))
            .order_by(AuditEvent.created_at.desc())
            .limit(200)
        ).scalars()
    )
    users = _users(db, (e.actor_id for e in events))
    return [
        ActivityOut(
            id=str(e.id),
            action=e.action,
            actor=users.get(e.actor_id) if e.actor_id else None,
            before=e.before,
            after=e.after,
            created_at=e.created_at,
        )
        for e in events
    ]


# ---------------------------------------------------------------------------------------------- structure


def _require_structure(principal: Principal, rfp: Rfp) -> None:
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)


def _next_path(db: Session, rfp_id: uuid.UUID, parent: Section | None) -> tuple[str, int]:
    same_parent = Section.parent_id == parent.id if parent else Section.parent_id.is_(None)
    siblings = db.execute(select(func.count()).where(Section.rfp_id == rfp_id, same_parent)).scalar_one()
    used = set(db.execute(select(Section.path).where(Section.rfp_id == rfp_id)).scalars())
    n = int(siblings) + 1
    while True:
        path = f"{parent.path}.{n}" if parent else f"M{n}"
        if path not in used:
            return path[:64], int(siblings)
        n += 1


def create_section(db: Session, principal: Principal, rfp_id: uuid.UUID, body: SectionCreate) -> SectionItem:
    rfp = access.get_visible_rfp(db, principal, rfp_id, for_update=True)
    _require_structure(principal, rfp)
    parent: Section | None = None
    if body.parent_id:
        parent = db.get(Section, _uuid(body.parent_id, "parent"))
        if parent is None or parent.rfp_id != rfp.id or parent.deleted_at is not None:
            raise AppError("The parent section does not exist.", code="invalid_parent")
    path, ordinal = _next_path(db, rfp.id, parent)
    s = Section(
        tenant_id=rfp.tenant_id,
        rfp_id=rfp.id,
        parent_id=parent.id if parent else None,
        path=path,
        depth=(parent.depth + 1) if parent else 0,
        ordinal=ordinal,
        node_kind="leaf",
        node_role=body.node_role,
        name=body.name.strip(),
        requirement_text=body.requirement_text.strip(),
        required_level=None if body.required_level == "none" else body.required_level,
        response_format=body.response_format,
        section_type=body.section_type,
        status=extraction.initial_status("leaf", body.node_role),
        source="manual",
        created_by=principal.user_id,
        updated_by=principal.user_id,
    )
    db.add(s)
    db.flush()
    if body.node_role in extraction.NEEDS_WORK:
        db.add(SectionAssignee(section_id=s.id, user_id=rfp.owner_user_id, role="owner", assigned_by=principal.user_id))
    extraction.refresh_kinds(db, rfp.id)
    _audit(db, principal, rfp, "section.create", s.id, after={"path": s.path, "name": s.name, "role": s.node_role})
    db.commit()
    db.refresh(s)
    return _items(db, [s])[0]


def update_section(
    db: Session, principal: Principal, section_id: uuid.UUID, body: SectionUpdate, expected_version: int | None
) -> SectionItem:
    s, rfp = _section(db, principal, section_id, lock=True)
    _require_structure(principal, rfp)
    if expected_version is not None and expected_version != s.version:
        raise PreconditionFailed()
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}
    for field, value in changes.items():
        attr = field
        if field == "required_level":
            value = None if value == "none" else value
        if isinstance(value, str) and field in ("name", "requirement_text"):
            value = value.strip()
        old = getattr(s, attr)
        if old == value:
            continue
        before[field], after[field] = old, value
        setattr(s, attr, value)
    if not after:
        return _items(db, [s])[0]
    if "node_role" in after:
        s.node_role_overridden = True
        if s.node_kind == "leaf":
            new_role = after["node_role"]
            if new_role == "informational":
                s.status = "acknowledged"
            elif s.status in ("acknowledged", "confirmed") or s.status is None:
                s.status = "pending"
    if "section_type" in after:
        s.section_type_overridden = True
    if "requirement_text" in after or "name" in after:
        s.changed_by_extraction_at = None  # a person has reviewed the clause
    s.version += 1
    s.updated_by = principal.user_id
    action = "section.type_override" if set(after) & {"node_role", "section_type"} else "section.update"
    _audit(db, principal, rfp, action, s.id, before=before, after=after)
    db.commit()
    db.refresh(s)
    return _items(db, [s])[0]


def delete_section(db: Session, principal: Principal, section_id: uuid.UUID) -> None:
    s, rfp = _section(db, principal, section_id, lock=True)
    _require_structure(principal, rfp)
    rows = list(db.execute(select(Section).where(Section.rfp_id == rfp.id, Section.deleted_at.is_(None))).scalars())
    children: dict[uuid.UUID | None, list[Section]] = defaultdict(list)
    for r in rows:
        children[r.parent_id].append(r)
    doomed = [s]
    i = 0
    while i < len(doomed):
        doomed.extend(children.get(doomed[i].id, []))
        i += 1
    now = utcnow()
    for r in doomed:
        r.deleted_at, r.deleted_by = now, principal.user_id
    db.flush()
    extraction.refresh_kinds(db, rfp.id)
    _audit(db, principal, rfp, "section.delete", s.id, before={"path": s.path, "name": s.name, "count": len(doomed)})
    db.commit()


def set_target_date(db: Session, principal: Principal, section_id: uuid.UUID, target: date | None) -> SectionItem:
    s, rfp = _section(db, principal, section_id, lock=True)
    if not can_assign(principal, rfp):
        raise Forbidden("You cannot set target dates on this RFP.", code="cannot_assign")
    access.require_not_archived(rfp)
    before = s.target_date
    s.target_date = target
    s.updated_by = principal.user_id
    _audit(
        db,
        principal,
        rfp,
        "section.target_date",
        s.id,
        before={"target_date": before.isoformat() if before else None},
        after={"target_date": target.isoformat() if target else None},
    )
    db.commit()
    db.refresh(s)
    return _items(db, [s])[0]


# ---------------------------------------------------------------------------------------------- assignees


def _assignable(db: Session, rfp: Rfp, user_id: uuid.UUID) -> User:
    domains = ptypes.rfp_domain_ids(db, rfp)
    from yrfp.models import DomainMembership

    user = db.execute(
        select(User)
        .join(DomainMembership, DomainMembership.user_id == User.id)
        .where(
            User.id == user_id,
            User.tenant_id == rfp.tenant_id,
            User.is_active.is_(True),
            DomainMembership.business_domain_id.in_(domains),
        )
    ).scalar()
    if user is None:
        raise AppError(
            "The selected user is not an active member of this RFP's business domains.", code="user_not_in_domain"
        )
    return user


def _ensure_team(db: Session, principal: Principal, rfp: Rfp, user: User, role: str) -> None:
    """A section assignee joins the RFP team, so the team rule (D-020) lets them see the RFP."""
    if user.id == rfp.owner_user_id or db.get(RfpMember, (rfp.id, user.id)) is not None:
        return
    member_role = "reviewer" if role == "reviewer" else "contributor"
    db.add(RfpMember(rfp_id=rfp.id, user_id=user.id, role=member_role, added_by=principal.user_id))
    db.flush()
    _audit(
        db,
        principal,
        rfp,
        "rfp.member_set",
        rfp.id,
        entity_type="rfp",
        after={"user": str(user.id), "role": member_role, "reason": "section_assignment"},
    )


def _assign(
    db: Session, principal: Principal, rfp: Rfp, s: Section, user: User, role: str, *, notify_user: bool = True
) -> bool:
    existing = db.get(SectionAssignee, (s.id, user.id, role))
    if existing is not None:
        return False
    before = None
    if role == "owner":
        old = db.execute(
            select(SectionAssignee).where(SectionAssignee.section_id == s.id, SectionAssignee.role == "owner")
        ).scalar_one_or_none()
        if old is not None:  # adding an owner replaces the existing owner (Emplay)
            before = {"user": str(old.user_id), "role": "owner"}
            db.delete(old)
            db.flush()
    _ensure_team(db, principal, rfp, user, role)
    db.add(SectionAssignee(section_id=s.id, user_id=user.id, role=role, assigned_by=principal.user_id))
    _audit(db, principal, rfp, "section.assign", s.id, before=before, after={"user": str(user.id), "role": role})
    from yrfp.collab import notify  # Phase 7

    if not notify_user:
        return True
    notify.notify(
        db,
        rfp=rfp,
        user_ids=[user.id],
        kind="section_assigned",
        title=f"Assigned as {role}: {s.path} {s.name}",
        body=f'You were assigned in "{rfp.title}".',
        section=s,
        actor_id=principal.user_id,
    )
    return True


def add_assignee(db: Session, principal: Principal, section_id: uuid.UUID, user_id: str, role: str) -> SectionItem:
    s, rfp = _section(db, principal, section_id, lock=True)
    if not can_assign(principal, rfp):
        raise Forbidden("You cannot assign sections on this RFP.", code="cannot_assign")
    access.require_not_archived(rfp)
    user = _assignable(db, rfp, _uuid(user_id, "user"))
    _assign(db, principal, rfp, s, user, role)
    db.commit()
    db.refresh(s)
    return _items(db, [s])[0]


def remove_assignee(
    db: Session, principal: Principal, section_id: uuid.UUID, user_id: uuid.UUID, role: str
) -> SectionItem:
    s, rfp = _section(db, principal, section_id, lock=True)
    if not can_assign(principal, rfp):
        raise Forbidden("You cannot assign sections on this RFP.", code="cannot_assign")
    access.require_not_archived(rfp)
    a = db.get(SectionAssignee, (s.id, user_id, role))
    if a is None:
        raise NotFound()
    db.delete(a)
    _audit(db, principal, rfp, "section.unassign", s.id, before={"user": str(user_id), "role": role})
    db.commit()
    db.refresh(s)
    return _items(db, [s])[0]


def bulk_assign(db: Session, principal: Principal, rfp_id: uuid.UUID, body: BulkAssignIn) -> int:
    """All-or-nothing: if any selected section cannot be assigned, nothing changes and every reason is listed."""
    rfp = access.get_visible_rfp(db, principal, rfp_id, for_update=True)
    if not can_assign(principal, rfp):
        raise Forbidden("You cannot assign sections on this RFP.", code="cannot_assign")
    access.require_not_archived(rfp)
    user = _assignable(db, rfp, _uuid(body.user_id, "user"))
    ids = []
    errors: list[dict[str, str]] = []
    for raw in dict.fromkeys(body.section_ids):
        try:
            ids.append(uuid.UUID(raw))
        except ValueError:
            errors.append({"sectionId": raw, "reason": "invalid_id"})
    rows = {
        r.id: r
        for r in db.execute(
            select(Section).where(Section.id.in_(ids), Section.rfp_id == rfp.id, Section.deleted_at.is_(None))
        ).scalars()
    }
    owners = set(
        db.execute(
            select(SectionAssignee.section_id).where(
                SectionAssignee.section_id.in_(ids), SectionAssignee.role == "owner"
            )
        ).scalars()
    )
    for sid in ids:
        if sid not in rows:
            errors.append({"sectionId": str(sid), "reason": "not_found"})
        elif body.role != "owner" and sid not in owners:
            errors.append({"sectionId": str(sid), "reason": "owner_required"})
    if errors:
        raise AppError(
            "Some sections cannot be assigned. Nothing was changed.",
            code="bulk_assign_rejected",
            extra={"errors": errors},
        )
    for sid in ids:
        s = rows[sid]
        _assign(db, principal, rfp, s, user, body.role)
        if body.target_date is not None:
            s.target_date = body.target_date
    db.commit()
    return len(ids)


# ---------------------------------------------------------------------------------------------- responses


def _require_worker(db: Session, principal: Principal, rfp: Rfp, s: Section, permission: str) -> None:
    access.require_not_archived(rfp)
    if not principal.can(permission):
        raise Forbidden(code="permission_denied", extra={"missing": [permission]})
    if access.can_manage(principal, rfp):
        return
    if not _roles_on(db, s.id, principal.user_id) & {"owner", "contributor"}:
        raise Forbidden("Only the section owner or a contributor can do this.", code="not_assigned")


def add_response(db: Session, principal: Principal, section_id: uuid.UUID, body: ResponseIn) -> SectionDetail:
    s, rfp = _section(db, principal, section_id, lock=True)
    _require_worker(db, principal, rfp, s, "edit_sections")
    if s.node_kind != "leaf" or s.node_role not in RESPONDABLE:
        raise Conflict("This section does not take a written response.", code="no_response_needed")
    current = _current(db, s.id)
    if body.base_version_no is not None and current is not None and current.version_no != body.base_version_no:
        raise Conflict(
            f"Someone saved version {current.version_no} while you were editing. Reload to see it.",
            code="version_conflict",
        )
    latest = db.execute(select(func.max(SectionResponse.version_no)).where(SectionResponse.section_id == s.id)).scalar()
    if current is not None:
        current.is_current = False
        db.flush()
    r = SectionResponse(
        section_id=s.id,
        version_no=(latest or 0) + 1,
        parent_response_id=current.id if current else None,
        body_text=body.body.strip(),
        origin="human",
        is_current=True,
        created_by=principal.user_id,
    )
    db.add(r)
    _after_answer_changed(s)
    s.version += 1
    s.updated_by = principal.user_id
    _touch_rfp_in_progress(db, rfp)
    db.flush()
    _audit(db, principal, rfp, "section.response_saved", s.id, after={"version": r.version_no, "status": s.status})
    db.commit()
    return section_detail(db, principal, s.id)


def _after_answer_changed(s: Section) -> None:
    """A new or promoted answer makes the section 'drafted'; an approved section then needs re-approval."""
    if s.status == "approved":
        s.needs_reapproval = True
    s.status = "drafted"


def promote_response(db: Session, principal: Principal, section_id: uuid.UUID, response_id: uuid.UUID) -> SectionDetail:
    s, rfp = _section(db, principal, section_id, lock=True)
    _require_worker(db, principal, rfp, s, "edit_sections")
    target = db.get(SectionResponse, response_id)
    if target is None or target.section_id != s.id:
        raise NotFound()
    if not target.is_current:
        current = _current(db, s.id)
        if current is not None:
            current.is_current = False
            db.flush()
        target.is_current = True
        _after_answer_changed(s)
        s.version += 1
        s.updated_by = principal.user_id
        _audit(db, principal, rfp, "section.response_promoted", s.id, after={"version": target.version_no})
    db.commit()
    return section_detail(db, principal, s.id)


def _review(
    db: Session,
    principal: Principal,
    rfp: Rfp,
    s: Section,
    action: str,
    comment: str | None,
    response_id: uuid.UUID | None,
) -> None:
    db.add(
        ReviewAction(
            section_id=s.id, response_id=response_id, action=action, actor_id=principal.user_id, comment=comment
        )
    )
    from yrfp.collab import notify  # Phase 7: review requests, approvals, change requests

    notify.on_review(db, rfp, s, action, principal.user_id, comment)


def submit(db: Session, principal: Principal, section_id: uuid.UUID) -> SectionDetail:
    s, rfp = _section(db, principal, section_id, lock=True)
    _require_worker(db, principal, rfp, s, "submit_for_review")
    current = _current(db, s.id)
    if s.status not in ("drafted", "changes_requested") or current is None:
        raise Conflict("Only a drafted answer can be submitted for review.", code="invalid_section_status")
    before = s.status
    s.status = "submitted"
    s.version += 1
    _review(db, principal, rfp, s, "submit", None, current.id)
    _audit(db, principal, rfp, "section.submitted", s.id, before={"status": before}, after={"status": "submitted"})
    roll_up_review_status(db, rfp)
    db.commit()
    return section_detail(db, principal, s.id)


def _may_self_approve(principal: Principal, rfp: Rfp, roles: set[str]) -> bool:
    """The section owner and the RFP owner may approve an answer they wrote themselves (D-045, Q-44)."""
    return rfp.owner_user_id == principal.user_id or "owner" in roles


def _check_not_self(db: Session, principal: Principal, rfp: Rfp, s: Section, current: SectionResponse) -> None:
    if current.created_by == principal.user_id and not _may_self_approve(
        principal, rfp, _roles_on(db, s.id, principal.user_id)
    ):
        raise Forbidden(
            "You wrote the current answer. Only the section owner or the RFP owner may review their own answer.",
            code="self_approval",
        )


def _require_reviewer(db: Session, principal: Principal, rfp: Rfp, s: Section) -> SectionResponse:
    access.require_not_archived(rfp)
    roles = _roles_on(db, s.id, principal.user_id)
    if not (access.can_manage(principal, rfp) or principal.can("approve_rfp") or roles & {"owner", "reviewer"}):
        raise Forbidden("Only a reviewer or the section owner can review this section.", code="not_reviewer")
    current = _current(db, s.id)
    if current is None:
        raise Conflict("There is no answer to review yet.", code="invalid_section_status")
    return current


def approve(db: Session, principal: Principal, section_id: uuid.UUID, comment: str | None) -> SectionDetail:
    s, rfp = _section(db, principal, section_id, lock=True)
    current = _require_reviewer(db, principal, rfp, s)
    if s.status not in ("drafted", "submitted"):
        raise Conflict("Only a drafted or submitted answer can be approved.", code="invalid_section_status")
    _check_not_self(db, principal, rfp, s, current)
    before = s.status
    s.status, s.needs_reapproval = "approved", False
    s.version += 1
    _review(db, principal, rfp, s, "approve", (comment or "").strip() or None, current.id)
    _audit(db, principal, rfp, "section.approved", s.id, before={"status": before}, after={"status": "approved"})
    roll_up_review_status(db, rfp)
    db.commit()
    return section_detail(db, principal, s.id)


def request_changes(db: Session, principal: Principal, section_id: uuid.UUID, comment: str | None) -> SectionDetail:
    text = (comment or "").strip()
    if not text:
        raise Unprocessable("Say what needs to change.", code="comment_required")
    s, rfp = _section(db, principal, section_id, lock=True)
    current = _require_reviewer(db, principal, rfp, s)
    if s.status not in ("drafted", "submitted", "approved"):
        raise Conflict("Changes can only be requested on an answered section.", code="invalid_section_status")
    _check_not_self(db, principal, rfp, s, current)
    before = s.status
    s.status, s.needs_reapproval = "changes_requested", False
    s.version += 1
    _review(db, principal, rfp, s, "request_changes", text, current.id)
    db.add(SectionComment(section_id=s.id, response_id=current.id, author_id=principal.user_id, body=text))
    _audit(
        db,
        principal,
        rfp,
        "section.changes_requested",
        s.id,
        before={"status": before},
        after={"status": "changes_requested"},
    )
    roll_up_review_status(db, rfp)
    db.commit()
    return section_detail(db, principal, s.id)


def confirm(db: Session, principal: Principal, section_id: uuid.UUID) -> SectionDetail:
    s, rfp = _section(db, principal, section_id, lock=True)
    _require_worker(db, principal, rfp, s, "edit_sections")
    if s.node_role != "instruction" or s.status != "pending":
        raise Conflict("Only a pending instruction can be confirmed.", code="invalid_section_status")
    s.status = "confirmed"
    s.version += 1
    _review(db, principal, rfp, s, "confirm", None, None)
    _audit(db, principal, rfp, "section.confirmed", s.id, before={"status": "pending"}, after={"status": "confirmed"})
    db.commit()
    return section_detail(db, principal, s.id)


# ---------------------------------------------------------------------------------------------- comments


def add_comment(db: Session, principal: Principal, section_id: uuid.UUID, body: CommentIn) -> CommentOut:
    s, rfp = _section(db, principal, section_id)
    access.require_not_archived(rfp)
    response_id = parent_id = None
    if body.response_id:
        r = db.get(SectionResponse, _uuid(body.response_id, "response"))
        if r is None or r.section_id != s.id:
            raise AppError("Unknown response.", code="invalid_response")
        response_id = r.id
    if body.parent_comment_id:
        p = db.get(SectionComment, _uuid(body.parent_comment_id, "comment"))
        if p is None or p.section_id != s.id:
            raise AppError("Unknown comment.", code="invalid_comment")
        parent_id = p.id
    c = SectionComment(
        section_id=s.id,
        response_id=response_id,
        parent_comment_id=parent_id,
        author_id=principal.user_id,
        body=body.body.strip(),
    )
    db.add(c)
    db.flush()
    _audit(db, principal, rfp, "section.comment", s.id, after={"comment": str(c.id)})
    from yrfp.collab import notify  # Phase 7: everyone working on the section, and the answer's author

    people = notify.section_people(db, s.id, ("owner", "contributor", "reviewer"))
    notify.notify(
        db,
        rfp=rfp,
        user_ids=[*people, notify.answer_author(db, s.id)],
        kind="comment_added",
        title=f"New comment: {s.path} {s.name}",
        body=c.body[:500],
        section=s,
        actor_id=principal.user_id,
    )
    db.commit()
    return _comment_out(c, _users(db, [c.author_id]))


def resolve_comment(db: Session, principal: Principal, section_id: uuid.UUID, comment_id: uuid.UUID) -> CommentOut:
    s, rfp = _section(db, principal, section_id)
    access.require_not_archived(rfp)
    c = db.get(SectionComment, comment_id)
    if c is None or c.section_id != s.id:
        raise NotFound()
    roles = _roles_on(db, s.id, principal.user_id)
    if not (c.author_id == principal.user_id or access.can_manage(principal, rfp) or "owner" in roles):
        raise Forbidden(
            "Only the author, the section owner or an RFP manager can resolve a comment.", code="cannot_resolve"
        )
    if c.resolved_at is None:
        c.resolved_at, c.resolved_by = utcnow(), principal.user_id
        _audit(db, principal, rfp, "section.comment_resolved", s.id, after={"comment": str(c.id)})
        db.commit()
    return _comment_out(c, _users(db, [c.author_id, c.resolved_by]))


# ---------------------------------------------------------------------------------------------- snapshots, findings


def restore_snapshot(
    db: Session, principal: Principal, rfp_id: uuid.UUID, snapshot_id: uuid.UUID, section_ids: list[str]
) -> int:
    rfp = access.get_visible_rfp(db, principal, rfp_id, for_update=True)
    _require_structure(principal, rfp)
    snap = db.get(ExtractionSnapshot, snapshot_id)
    if snap is None or snap.rfp_id != rfp.id:
        raise NotFound()
    if snap.restored_at or snap.dismissed_at:
        raise Conflict("This change list was already closed.", code="snapshot_closed")
    removed = {r["id"] for r in snap.data.get("removed", [])}
    wanted = {str(_uuid(x)) for x in section_ids} & removed if section_ids else removed
    restored = 0
    by_id = {str(r.id): r for r in db.execute(select(Section).where(Section.rfp_id == rfp.id)).scalars()}
    for sid in wanted:
        r = by_id.get(sid)
        while r is not None and r.deleted_at is not None:
            r.deleted_at, r.deleted_by = None, None
            restored += 1
            r = by_id.get(str(r.parent_id)) if r.parent_id else None
    db.flush()
    extraction.refresh_kinds(db, rfp.id)
    extraction._default_owner(db, rfp)
    snap.restored_at, snap.restored_by = utcnow(), principal.user_id
    _audit(db, principal, rfp, "rfp.sections_restored", rfp.id, entity_type="rfp", after={"restored": restored})
    db.commit()
    return restored


def dismiss_snapshot(db: Session, principal: Principal, rfp_id: uuid.UUID, snapshot_id: uuid.UUID) -> None:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    _require_structure(principal, rfp)
    snap = db.get(ExtractionSnapshot, snapshot_id)
    if snap is None or snap.rfp_id != rfp.id:
        raise NotFound()
    if snap.dismissed_at is None:
        snap.dismissed_at, snap.dismissed_by = utcnow(), principal.user_id
        db.commit()


def list_findings(db: Session, principal: Principal, rfp_id: uuid.UUID) -> list[FindingOut]:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    rows = db.execute(
        select(ExtractionFinding, RfpFile.filename)
        .outerjoin(RfpFile, RfpFile.id == ExtractionFinding.file_id)
        .where(ExtractionFinding.rfp_id == rfp.id, ExtractionFinding.status == "open")
        .order_by(ExtractionFinding.created_at)
    ).all()
    return [
        FindingOut(
            id=str(f.id),
            file_id=str(f.file_id) if f.file_id else None,
            filename=name,
            page_no=f.page_no,
            text=f.text,
            status=f.status,
        )
        for f, name in rows
    ]


def _finding(
    db: Session, principal: Principal, rfp_id: uuid.UUID, finding_id: uuid.UUID
) -> tuple[ExtractionFinding, Rfp]:
    rfp = access.get_visible_rfp(db, principal, rfp_id, for_update=True)
    _require_structure(principal, rfp)
    f = db.get(ExtractionFinding, finding_id)
    if f is None or f.rfp_id != rfp.id:
        raise NotFound()
    if f.status != "open":
        raise Conflict("This finding was already handled.", code="finding_closed")
    return f, rfp


def dismiss_finding(db: Session, principal: Principal, rfp_id: uuid.UUID, finding_id: uuid.UUID) -> None:
    f, rfp = _finding(db, principal, rfp_id, finding_id)
    f.status, f.resolved_by, f.resolved_at = "dismissed", principal.user_id, utcnow()
    _audit(db, principal, rfp, "rfp.finding_dismissed", rfp.id, entity_type="rfp", after={"text": f.text[:200]})
    db.commit()


def add_finding(db: Session, principal: Principal, rfp_id: uuid.UUID, finding_id: uuid.UUID) -> SectionItem:
    """Turn a possibly-missed sentence into a manual requirement under the section that cites that page."""
    f, rfp = _finding(db, principal, rfp_id, finding_id)
    parent: Section | None = None
    if f.file_id and f.page_no:
        candidates = db.execute(
            select(Section)
            .where(
                Section.rfp_id == rfp.id,
                Section.deleted_at.is_(None),
                Section.source_file_id == f.file_id,
                Section.source_page_from <= f.page_no,
                Section.source_page_to >= f.page_no,
            )
            .order_by(Section.depth.desc())
        ).scalars()
        for c in candidates:
            parent = c if c.node_kind == "group" else (db.get(Section, c.parent_id) if c.parent_id else None)
            break
    words = f.text.split()
    item = create_section(
        db,
        principal,
        rfp.id,
        SectionCreate(
            parent_id=str(parent.id) if parent else None,
            name=" ".join(words[:10])[:300],
            requirement_text=f.text,
            node_role="requirement",
            required_level="mandatory",
        ),
    )
    f = db.get(ExtractionFinding, finding_id) or f
    f.status, f.resolved_by, f.resolved_at, f.section_id = "added", principal.user_id, utcnow(), uuid.UUID(item.id)
    s = db.get(Section, uuid.UUID(item.id))
    if s is not None and f.file_id and f.page_no:
        file = db.get(RfpFile, f.file_id)
        run = db.get(ExtractionRun, rfp.id)
        order = run.file_ids if run else []
        label = f"F{order.index(str(f.file_id)) + 1}" if str(f.file_id) in order else "F?"
        s.source_file_id, s.source_page_from, s.source_page_to = f.file_id, f.page_no, f.page_no
        s.citations = [
            {"fileId": str(f.file_id), "filename": file.filename if file else "", "label": label, "page": f.page_no}
        ]
    db.commit()
    if s is None:
        return item
    db.refresh(s)
    return _items(db, [s])[0]


def release_member(db: Session, principal: Principal, rfp: Rfp, user_id: uuid.UUID) -> int:
    """A user removed from the RFP team loses every section assignment on that RFP.

    Sections they owned go back to the RFP owner, so every section that needs work keeps an owner. Called by
    ``rfps.service.remove_member``; each change is audited on the section. Returns the number of assignments removed.
    """
    rows = list(
        db.execute(
            select(SectionAssignee)
            .join(Section, Section.id == SectionAssignee.section_id)
            .where(Section.rfp_id == rfp.id, SectionAssignee.user_id == user_id)
        ).scalars()
    )
    for a in rows:
        db.delete(a)
        _audit(
            db,
            principal,
            rfp,
            "section.unassign",
            a.section_id,
            before={"user": str(user_id), "role": a.role},
            after={"reason": "removed_from_team"},
        )
    db.flush()
    for a in rows:
        owner_back = a.role == "owner" and rfp.owner_user_id != user_id
        if owner_back and db.get(SectionAssignee, (a.section_id, rfp.owner_user_id, "owner")) is None:
            db.add(
                SectionAssignee(
                    section_id=a.section_id, user_id=rfp.owner_user_id, role="owner", assigned_by=principal.user_id
                )
            )
            _audit(
                db,
                principal,
                rfp,
                "section.assign",
                a.section_id,
                after={"user": str(rfp.owner_user_id), "role": "owner", "reason": "owner_removed_from_team"},
            )
    db.flush()
    return len(rows)
