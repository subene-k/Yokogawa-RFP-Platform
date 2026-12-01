"""Home dashboard data (Emplay Home: tiles + recent activity). Every figure is a SQL aggregate over RFPs the
caller is allowed to see; nothing is stored or estimated."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Query
from sqlalchemy import ColumnElement, and_, case, func, select

from yrfp.auth.deps import CurrentPrincipal, DbSession
from yrfp.core.db import utcnow
from yrfp.core.schemas import ApiModel
from yrfp.models import BusinessDomain, Rfp
from yrfp.rfps import access, service
from yrfp.rfps.schemas import RfpListItem
from yrfp.rfps.status import TILE_IN_PROGRESS, TILE_NEW, TILE_READY_TO_EXPORT, TILE_SUBMITTED

router = APIRouter(prefix="/home", tags=["home"])


class HomeCounts(ApiModel):
    total: int
    new: int
    in_progress: int
    ready_to_export: int
    submitted: int
    due_this_week: int
    overdue: int


@router.get("/counts", response_model=HomeCounts)
def counts(
    principal: CurrentPrincipal, db: DbSession, domain: str | None = Query(default=None, max_length=16)
) -> HomeCounts:
    now = utcnow()
    week = now + timedelta(days=7)
    open_rfp = Rfp.status != "submitted"

    def n(cond: ColumnElement[bool]) -> ColumnElement[int]:
        return func.coalesce(func.sum(case((cond, 1), else_=0)), 0)

    stmt = (
        select(
            func.count(Rfp.id),
            n(Rfp.status.in_(TILE_NEW)),
            n(Rfp.status.in_(TILE_IN_PROGRESS)),
            n(Rfp.status.in_(TILE_READY_TO_EXPORT)),
            n(Rfp.status.in_(TILE_SUBMITTED)),
            n(and_(open_rfp, Rfp.due_at >= now, Rfp.due_at < week)),
            n(and_(open_rfp, Rfp.due_at < now)),
        )
        .join(BusinessDomain, BusinessDomain.id == Rfp.business_domain_id)
        .where(access.visibility_filter(principal), Rfp.archived_at.is_(None))
    )
    if domain:
        stmt = stmt.where(BusinessDomain.code == domain.strip().upper())
    total, new, in_prog, ready, submitted, due, overdue = db.execute(stmt).one()
    return HomeCounts(
        total=total,
        new=new,
        in_progress=in_prog,
        ready_to_export=ready,
        submitted=submitted,
        due_this_week=due,
        overdue=overdue,
    )


@router.get("/activity", response_model=list[RfpListItem])
def activity(
    principal: CurrentPrincipal, db: DbSession, limit: int = Query(default=15, ge=1, le=50)
) -> list[RfpListItem]:
    items, _ = service.list_rfps(
        db,
        principal,
        q=None,
        statuses=[],
        domain=None,
        mine=False,
        archived=False,
        sort="-updated_at",
        page=1,
        page_size=limit,
    )
    return items
