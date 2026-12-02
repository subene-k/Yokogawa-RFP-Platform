"""Due-date reminders (D-072). Run once a day by the scheduler (Celery beat).

For every open leaf section (not approved / acknowledged / confirmed) of a live RFP (not archived, not submitted),
each owner and contributor gets:

- ``due_soon`` once when the section's due date (its target date, else the RFP deadline) is within
  ``due_reminder_days`` days;
- ``overdue`` once when the due date has passed.

Reminders are grouped: one notification per person, RFP and kind, listing the sections. ``due_reminders`` records
what was sent, so a re-run on the same day (or a later day) never repeats a reminder; a new due date gets new ones.
Users who switched reminders off (``reminders_enabled = false``) get none. Delivery uses the normal notification
path (in-app + e-mail with the user's e-mail choices).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from yrfp.collab import notify
from yrfp.collab.service import DONE, _due
from yrfp.models import DueReminder, NotificationPreference, Rfp, Section, SectionAssignee

REMIND_ROLES = ("owner", "contributor")
CLOSED_RFP_STATUSES = ("submitted",)
MAX_LISTED = 10


def _label(s: Section) -> str:
    return f"{s.path} {s.name}".strip()


def send_due_reminders(db: Session, *, days: int, today: date | None = None) -> dict[str, int]:
    """Creates the reminders that are due today. Returns counts per kind (notifications created)."""
    today = today or datetime.now(UTC).date()
    horizon = today + timedelta(days=days)
    rows = db.execute(
        select(SectionAssignee.user_id, Section, Rfp)
        .join(Section, Section.id == SectionAssignee.section_id)
        .join(Rfp, Rfp.id == Section.rfp_id)
        .where(
            SectionAssignee.role.in_(REMIND_ROLES),
            Section.deleted_at.is_(None),
            Section.node_kind == "leaf",
            Rfp.archived_at.is_(None),
            Rfp.status.not_in(CLOSED_RFP_STATUSES),
        )
    ).all()
    off = set(
        db.execute(
            select(NotificationPreference.user_id).where(NotificationPreference.reminders_enabled.is_(False))
        ).scalars()
    )
    # (user, rfp, kind) -> sections; one reminder row per section so nothing repeats.
    groups: dict[tuple[uuid.UUID, uuid.UUID, str], list[tuple[Section, date]]] = defaultdict(list)
    rfps: dict[uuid.UUID, Rfp] = {}
    seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for user_id, s, rfp in rows:
        if user_id in off or (s.status or "") in DONE or (user_id, s.id) in seen:
            continue
        seen.add((user_id, s.id))
        due = _due(s, rfp)
        if due is None or due > horizon:
            continue
        kind = "overdue" if due < today else "due_soon"
        rfps[rfp.id] = rfp
        groups[(user_id, rfp.id, kind)].append((s, due))

    counts = {"due_soon": 0, "overdue": 0}
    for (user_id, rfp_id, kind), items in groups.items():
        fresh: list[tuple[Section, date]] = []
        for s, due in items:
            res = db.execute(
                insert(DueReminder)
                .values(id=uuid.uuid4(), section_id=s.id, user_id=user_id, kind=kind, due_on=due)
                .on_conflict_do_nothing(constraint="uq_due_reminders_once")
                .returning(DueReminder.id)
            ).first()
            if res is not None:
                fresh.append((s, due))
        if not fresh:
            continue
        rfp = rfps[rfp_id]
        fresh.sort(key=lambda x: (x[1], x[0].ordinal, x[0].path))
        n = len(fresh)
        what = f"{n} section{'s' if n != 1 else ''}"
        title = f"Overdue: {what} in {rfp.title}" if kind == "overdue" else f"Due soon: {what} in {rfp.title}"
        lines = [f"- {_label(s)} (due {due.isoformat()})" for s, due in fresh[:MAX_LISTED]]
        if n > MAX_LISTED:
            lines.append(f"- and {n - MAX_LISTED} more")
        counts[kind] += notify.notify(
            db,
            rfp=rfp,
            user_ids=[user_id],
            kind=kind,
            title=title,
            body="\n".join(lines),
            section=fresh[0][0] if n == 1 else None,
            actor_id=None,
        )
    db.commit()
    return counts
