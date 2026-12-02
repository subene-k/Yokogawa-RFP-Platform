"""Create notifications inside the caller's transaction; e-mail them after commit (worker).

Recipients never include the person who acted, inactive users, or users who can no longer see the RFP's domain.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from yrfp.models import Notification, Rfp, Section, SectionAssignee, SectionResponse, User
from yrfp.rfps import proposal_types as ptypes

_PENDING_KEY = "yrfp_notifications_pending"


def _active_users(db: Session, tenant_id: uuid.UUID, ids: Iterable[uuid.UUID | None]) -> list[User]:
    wanted = {i for i in ids if i}
    if not wanted:
        return []
    return list(
        db.execute(
            select(User).where(User.id.in_(wanted), User.tenant_id == tenant_id, User.is_active.is_(True))
        ).scalars()
    )


def notify(
    db: Session,
    *,
    rfp: Rfp,
    user_ids: Iterable[uuid.UUID | None],
    kind: str,
    title: str,
    body: str = "",
    section: Section | None = None,
    actor_id: uuid.UUID | None = None,
) -> int:
    """Adds one notification per recipient (not the actor). Returns the number created."""
    from yrfp.models import DomainMembership

    users = _active_users(db, rfp.tenant_id, user_ids)
    if not users:
        return 0
    domains = list(ptypes.rfp_domain_ids(db, rfp))
    members = set(
        db.execute(
            select(DomainMembership.user_id).where(
                DomainMembership.user_id.in_([u.id for u in users]),
                DomainMembership.business_domain_id.in_(domains),
            )
        ).scalars()
    )
    link = f"/rfps/{rfp.id}/sections/{section.id}" if section else f"/rfps/{rfp.id}"
    n = 0
    for u in users:
        if u.id == actor_id or u.id not in members:
            continue
        db.add(
            Notification(
                tenant_id=rfp.tenant_id,
                user_id=u.id,
                kind=kind,
                title=title[:300],
                body=body[:2000],
                link=link,
                rfp_id=rfp.id,
                section_id=section.id if section else None,
                actor_id=actor_id,
            )
        )
        n += 1
    if n:
        db.info[_PENDING_KEY] = True
    return n


@event.listens_for(Session, "after_commit")
def _send_after_commit(session: Session) -> None:
    """Queue e-mail delivery once the notifications are committed (never before, or the worker would miss them)."""
    if not session.info.pop(_PENDING_KEY, False):
        return
    try:
        from yrfp.worker import tasks

        tasks.send_notification_emails.delay()
    except Exception:  # noqa: BLE001, S110 - broker down: rows stay "pending" and go out with the next batch
        pass


def section_people(db: Session, section_id: uuid.UUID, roles: Iterable[str]) -> list[uuid.UUID]:
    return list(
        db.execute(
            select(SectionAssignee.user_id).where(
                SectionAssignee.section_id == section_id, SectionAssignee.role.in_(list(roles))
            )
        ).scalars()
    )


def answer_author(db: Session, section_id: uuid.UUID) -> uuid.UUID | None:
    return db.execute(
        select(SectionResponse.created_by).where(
            SectionResponse.section_id == section_id, SectionResponse.is_current.is_(True)
        )
    ).scalar_one_or_none()


def on_review(db: Session, rfp: Rfp, s: Section, action: str, actor_id: uuid.UUID, comment: str | None) -> None:
    """Notifications for the review flow (submit / approve / request changes)."""
    label = f"{s.path} {s.name}"
    if action == "submit":
        reviewers = section_people(db, s.id, ("reviewer", "owner"))
        notify(
            db,
            rfp=rfp,
            user_ids=[*reviewers, rfp.owner_user_id],
            kind="review_requested",
            title=f"Review requested: {label}",
            body=f'An answer in "{rfp.title}" was submitted for review.',
            section=s,
            actor_id=actor_id,
        )
    elif action == "approve":
        notify(
            db,
            rfp=rfp,
            user_ids=[answer_author(db, s.id), *section_people(db, s.id, ("owner", "contributor"))],
            kind="section_approved",
            title=f"Approved: {label}",
            body=f'The answer in "{rfp.title}" was approved.',
            section=s,
            actor_id=actor_id,
        )
    elif action == "request_changes":
        notify(
            db,
            rfp=rfp,
            user_ids=[answer_author(db, s.id), *section_people(db, s.id, ("owner", "contributor"))],
            kind="changes_requested",
            title=f"Changes requested: {label}",
            body=(comment or "")[:500],
            section=s,
            actor_id=actor_id,
        )
