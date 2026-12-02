"""Assignments across RFPs (Emplay M13, improved), reassignment, review requests, review history, notifications.

Everything is filtered in SQL by the caller's RFP visibility (domain membership and the team rule, D-020): rows of
RFPs the viewer cannot see are never returned. Progress counts only the user's own assigned leaves.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from yrfp.audit import service as audit_service
from yrfp.auth.principal import Principal
from yrfp.collab import notify
from yrfp.collab.schemas import (
    AssignedSection,
    AssignmentRow,
    AssignmentsOut,
    NotificationOut,
    NotificationPreferences,
    NotificationPreferencesOut,
    NotificationsOut,
    Option,
    ReassignIn,
    ReviewHistoryItem,
)
from yrfp.core.db import utcnow
from yrfp.core.errors import AppError, Conflict, Forbidden, NotFound
from yrfp.models import (
    BusinessDomain,
    Notification,
    NotificationPreference,
    ReviewAction,
    Rfp,
    Section,
    SectionAssignee,
    User,
)
from yrfp.models.collab import EMAIL_OPTIONAL_KINDS
from yrfp.requirements import service as req
from yrfp.rfps import access
from yrfp.rfps.schemas import UserBrief

DRAFTED = frozenset({"drafted", "submitted", "changes_requested", "approved"})
DONE = frozenset({"approved", "acknowledged", "confirmed"})


def _uuid(value: str | None, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise AppError(f"Invalid {what}.", code="invalid_id") from exc


def _due(s: Section, rfp: Rfp) -> date | None:
    if s.target_date:
        return s.target_date
    return rfp.due_at.astimezone(UTC).date() if rfp.due_at else None


def assignments(
    db: Session,
    principal: Principal,
    *,
    domain: str | None = None,
    rfp_id: str | None = None,
    assignee: str | None = None,
    customer: str | None = None,
    role: str | None = None,
    overdue_only: bool = False,
    today: date | None = None,
) -> AssignmentsOut:
    today = today or datetime.now(UTC).date()
    stmt = (
        select(SectionAssignee, Section, Rfp)
        .join(Section, Section.id == SectionAssignee.section_id)
        .join(Rfp, Rfp.id == Section.rfp_id)
        .where(
            access.visibility_filter(principal),
            Rfp.archived_at.is_(None),
            Section.deleted_at.is_(None),
            Section.node_kind == "leaf",
        )
    )
    if domain:
        d = db.execute(
            select(BusinessDomain.id).where(
                BusinessDomain.tenant_id == principal.tenant_id, BusinessDomain.code == domain
            )
        ).scalar_one_or_none()
        stmt = stmt.where(Rfp.business_domain_id == (d or uuid.uuid4()))
    if rfp_id:
        stmt = stmt.where(Rfp.id == _uuid(rfp_id, "RFP"))
    if assignee:
        stmt = stmt.where(
            SectionAssignee.user_id == (principal.user_id if assignee == "me" else _uuid(assignee, "user"))
        )
    if customer:
        stmt = stmt.where(Rfp.customer == customer)
    if role:
        stmt = stmt.where(SectionAssignee.role == role)
    rows = db.execute(stmt).all()

    groups: dict[tuple[uuid.UUID, uuid.UUID], list[tuple[SectionAssignee, Section, Rfp]]] = defaultdict(list)
    for a, s, r in rows:
        groups[(r.id, a.user_id)].append((a, s, r))
    users = req._users(db, [uid for _, uid in groups])
    domains = dict(db.execute(select(BusinessDomain.id, BusinessDomain.code)).all())
    out: list[AssignmentRow] = []
    for (_rid, uid), items in groups.items():
        rfp = items[0][2]
        by_section: dict[uuid.UUID, tuple[Section, set[str]]] = {}
        for a, s, _ in items:
            by_section.setdefault(s.id, (s, set()))[1].add(a.role)
        sections: list[AssignedSection] = []
        drafted = approved = queue = overdue = 0
        next_due: date | None = None
        for s, roles in sorted(by_section.values(), key=lambda x: (x[0].ordinal, x[0].path)):
            due = _due(s, rfp)
            done = (s.status or "") in DONE
            late = bool(due and due < today and not done)
            drafted += (s.status or "") in DRAFTED
            approved += s.status == "approved"
            queue += s.status == "submitted" and bool(roles & {"reviewer", "owner"})
            overdue += late
            if due and not done and (next_due is None or due < next_due):
                next_due = due
            main_role = next(r for r in ("owner", "reviewer", "contributor") if r in roles) if roles else "contributor"
            sections.append(
                AssignedSection(
                    id=str(s.id), path=s.path, name=s.name, status=s.status, role=main_role, due=due, overdue=late
                )
            )
        if overdue_only and not overdue:
            continue
        user = users.get(uid)
        if user is None:
            continue
        out.append(
            AssignmentRow(
                rfp_id=str(rfp.id),
                rfp_title=rfp.title,
                customer=rfp.customer,
                domain_code=domains.get(rfp.business_domain_id),
                rfp_due=rfp.due_at.astimezone(UTC).date() if rfp.due_at else None,
                user=user,
                roles=sorted({r for _, roles in by_section.values() for r in roles}),
                sections=sections,
                total=len(sections),
                drafted=drafted,
                approved=approved,
                review_queue=queue,
                overdue=overdue,
                next_due=next_due,
                can_reassign=rfp.archived_at is None and req.can_assign(principal, rfp),
            )
        )
    out.sort(key=lambda r: (r.next_due is None, r.next_due or date.max, r.rfp_title.lower(), r.user.display_name))
    # Filter options from what the viewer can see (unfiltered by the current selection).
    visible = db.execute(
        select(Rfp.id, Rfp.title, Rfp.customer).where(access.visibility_filter(principal), Rfp.archived_at.is_(None))
    ).all()
    people = db.execute(
        select(User.id, User.display_name)
        .join(SectionAssignee, SectionAssignee.user_id == User.id)
        .join(Section, Section.id == SectionAssignee.section_id)
        .join(Rfp, Rfp.id == Section.rfp_id)
        .where(access.visibility_filter(principal), Rfp.archived_at.is_(None), Section.deleted_at.is_(None))
        .distinct()
    ).all()
    return AssignmentsOut(
        rows=out,
        total_rows=len(out),
        rfps=sorted((Option(id=str(i), label=t) for i, t, _ in visible), key=lambda o: o.label.lower()),
        users=sorted((Option(id=str(i), label=n) for i, n in people), key=lambda o: o.label.lower()),
        customers=sorted({c for _, _, c in visible if c}),
    )


def reassign(db: Session, principal: Principal, body: ReassignIn) -> int:
    rfp = access.get_visible_rfp(db, principal, _uuid(body.rfp_id, "RFP"), for_update=True)
    access.require_not_archived(rfp)
    if not req.can_assign(principal, rfp):
        raise Forbidden(
            "Only the RFP owner or someone who can assign sections can reassign work.", code="permission_denied"
        )
    from_id, to_id = _uuid(body.from_user_id, "user"), _uuid(body.to_user_id, "user")
    if from_id == to_id:
        raise Conflict("Choose a different person.", code="same_user")
    target = req._assignable(db, rfp, to_id)
    stmt = (
        select(SectionAssignee, Section)
        .join(Section, Section.id == SectionAssignee.section_id)
        .where(Section.rfp_id == rfp.id, Section.deleted_at.is_(None), SectionAssignee.user_id == from_id)
    )
    if body.section_ids is not None:
        stmt = stmt.where(Section.id.in_([_uuid(x, "section") for x in body.section_ids]))
    moves = db.execute(stmt).all()
    if not moves:
        raise NotFound("Nothing to reassign.")
    moved = 0
    names: list[str] = []
    for a, s in moves:
        role = a.role
        db.delete(a)
        db.flush()
        req._audit(db, principal, rfp, "section.unassign", s.id, before={"user": str(from_id), "role": role})
        req._assign(db, principal, rfp, s, target, role, notify_user=False)
        moved += 1
        names.append(f"{s.path} {s.name}")
    req._audit(
        db,
        principal,
        rfp,
        "assignments.reassigned",
        rfp.id,
        entity_type="rfp",
        after={"from": str(from_id), "to": str(to_id), "sections": moved},
    )
    notify.notify(
        db,
        rfp=rfp,
        user_ids=[to_id],
        kind="section_reassigned",
        title=f"{moved} section(s) reassigned to you in {rfp.title}",
        body="; ".join(names[:10]) + (" …" if len(names) > 10 else ""),
        actor_id=principal.user_id,
    )
    db.commit()
    return moved


def request_review(db: Session, principal: Principal, section_id: uuid.UUID, user_id: str, message: str | None) -> None:
    s, rfp = req._section(db, principal, section_id, lock=True)
    access.require_not_archived(rfp)
    roles = req._roles_on(db, s.id, principal.user_id)
    if not (req.can_assign(principal, rfp) or roles & {"owner", "contributor"}):
        raise Forbidden(
            "Only the section owner, a contributor or someone who assigns work can request a review.",
            code="not_assigned",
        )
    if s.node_kind != "leaf":
        raise Conflict("Reviews are requested on requirements, not headings.", code="not_a_requirement")
    target = req._assignable(db, rfp, _uuid(user_id, "user"))
    if target.id == principal.user_id:
        raise Conflict("Ask someone else to review.", code="same_user")
    req._assign(db, principal, rfp, s, target, "reviewer", notify_user=False)
    req._audit(db, principal, rfp, "section.review_requested", s.id, after={"reviewer": str(target.id)})
    notify.notify(
        db,
        rfp=rfp,
        user_ids=[target.id],
        kind="review_requested",
        title=f"Review requested: {s.path} {s.name}",
        body=(message or f'Please review this answer in "{rfp.title}".')[:500],
        section=s,
        actor_id=principal.user_id,
    )
    db.commit()


def review_history(db: Session, principal: Principal, rfp_id: uuid.UUID, limit: int = 300) -> list[ReviewHistoryItem]:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    rows = db.execute(
        select(ReviewAction, Section.path, Section.name)
        .join(Section, Section.id == ReviewAction.section_id)
        .where(Section.rfp_id == rfp.id)
        .order_by(ReviewAction.created_at.desc())
        .limit(limit)
    ).all()
    users = req._users(db, [a.actor_id for a, _, _ in rows])
    return [
        ReviewHistoryItem(
            id=str(a.id),
            section_id=str(a.section_id),
            section_path=path,
            section_name=name,
            action=a.action,
            comment=a.comment,
            actor=users.get(a.actor_id) if a.actor_id else None,
            created_at=a.created_at,
        )
        for a, path, name in rows
    ]


def notifications(
    db: Session, principal: Principal, *, unread_only: bool = False, limit: int = 50, offset: int = 0
) -> NotificationsOut:
    base = select(Notification).where(Notification.user_id == principal.user_id)
    unread = db.execute(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == principal.user_id, Notification.read_at.is_(None))
    ).scalar_one()
    stmt = base.where(Notification.read_at.is_(None)) if unread_only else base
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = list(db.execute(stmt.order_by(Notification.created_at.desc()).offset(offset).limit(limit)).scalars())
    actors: dict[uuid.UUID, UserBrief] = req._users(db, [n.actor_id for n in rows])
    return NotificationsOut(
        items=[
            NotificationOut(
                id=str(n.id),
                kind=n.kind,
                title=n.title,
                body=n.body,
                link=n.link,
                rfp_id=str(n.rfp_id) if n.rfp_id else None,
                actor=actors.get(n.actor_id) if n.actor_id else None,
                created_at=n.created_at,
                read=n.read_at is not None,
            )
            for n in rows
        ],
        unread=int(unread),
        total=int(total),
    )


def mark_read(db: Session, principal: Principal, ids: list[str] | None, all_: bool) -> int:
    stmt = update(Notification).where(Notification.user_id == principal.user_id, Notification.read_at.is_(None))
    if not all_:
        if not ids:
            return 0
        stmt = stmt.where(Notification.id.in_([_uuid(i, "notification") for i in ids]))
    n = db.execute(stmt.values(read_at=utcnow())).rowcount  # type: ignore[attr-defined]
    db.commit()
    return int(n or 0)


def _prefs_out(p: NotificationPreference | None) -> NotificationPreferencesOut:
    from yrfp.collab import mailer
    from yrfp.core.config import get_settings

    return NotificationPreferencesOut(
        email_enabled=p.email_enabled if p else True,
        email_kinds_off=sorted(p.email_kinds_off or []) if p else [],
        reminders_enabled=p.reminders_enabled if p else True,
        kinds=list(EMAIL_OPTIONAL_KINDS),
        email_configured=mailer.configured(get_settings()),
    )


def get_preferences(db: Session, principal: Principal) -> NotificationPreferencesOut:
    return _prefs_out(db.get(NotificationPreference, principal.user_id))


def set_preferences(db: Session, principal: Principal, body: NotificationPreferences) -> NotificationPreferencesOut:
    unknown = sorted(set(body.email_kinds_off) - set(EMAIL_OPTIONAL_KINDS))
    if unknown:
        raise AppError(f"Unknown notification kind: {', '.join(unknown)}.", code="invalid_kind")
    p = db.get(NotificationPreference, principal.user_id)
    before = None
    if p is None:
        p = NotificationPreference(user_id=principal.user_id, tenant_id=principal.tenant_id)
        db.add(p)
    else:
        before = {
            "emailEnabled": p.email_enabled,
            "emailKindsOff": sorted(p.email_kinds_off or []),
            "remindersEnabled": p.reminders_enabled,
        }
    p.email_enabled = body.email_enabled
    p.email_kinds_off = sorted(set(body.email_kinds_off))
    p.reminders_enabled = body.reminders_enabled
    p.updated_at = utcnow()
    audit_service.record(
        db,
        tenant_id=principal.tenant_id,
        action="notification_preferences.update",
        entity_type="user",
        entity_id=principal.user_id,
        actor=principal,
        before=before,
        after={
            "emailEnabled": p.email_enabled,
            "emailKindsOff": p.email_kinds_off,
            "remindersEnabled": p.reminders_enabled,
        },
    )
    db.commit()
    return _prefs_out(p)
