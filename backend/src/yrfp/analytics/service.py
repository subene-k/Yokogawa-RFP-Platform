"""Usage & Impact and Win-Loss analytics (Phase 10, M14 / M15; D-101).

Every figure is a SQL aggregate over the platform's own records (no demo data, no literal numbers in the front-end):
RFPs and their status / outcome, sections, answer versions, review actions, response citations, exports and metered
AI calls. Scope: the caller's business domains (optionally one), within the chosen period. Win rate =
won / (won + lost); "no decision" is counted but excluded from the rate.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from yrfp.auth.principal import Principal
from yrfp.core.errors import NotFound
from yrfp.core.schemas import ApiModel
from yrfp.models import (
    AiCall,
    BusinessDomain,
    Export,
    ProposalType,
    ReviewAction,
    Rfp,
    RfpProposalType,
    RfpScorecard,
    Section,
    SectionResponse,
    User,
)
from yrfp.models.library import ResponseCitation
from yrfp.models.requirements import ExtractionRun


class Count(ApiModel):
    key: str
    value: float


class Bucket(ApiModel):
    key: str
    won: int
    lost: int
    no_decision: int
    win_rate: float | None


class ImpactOut(ApiModel):
    days: int
    domain: str | None
    rfps_created: int
    rfps_submitted: int
    status_counts: list[Count]
    avg_days_to_extraction: float | None
    avg_days_to_submission: float | None
    answers_written: int
    answers_by_origin: list[Count]
    approvals: int
    send_backs: int
    avg_hours_in_review: float | None
    library_reuse_rate: float | None
    exports: int
    exports_published: int
    ai_calls: int
    ai_tokens: int
    ai_cost_usd: float
    ai_local_share: float | None
    top_contributors: list[Count]


class OutcomeRow(ApiModel):
    rfp_id: str
    title: str
    customer: str | None
    outcome: str
    reason_code: str | None
    competitor: str | None
    price_position: str | None
    outcome_at: datetime | None
    scorecard_total: float | None


class WinLossOut(ApiModel):
    days: int
    domain: str | None
    totals: Bucket
    by_domain: list[Bucket]
    by_proposal_type: list[Bucket]
    by_customer: list[Bucket]
    by_competitor: list[Bucket]
    by_price_position: list[Bucket]
    by_quarter: list[Bucket]
    loss_reasons: list[Count]
    avg_scorecard_won: float | None
    avg_scorecard_lost: float | None
    recent: list[OutcomeRow]


def _scope(db: Session, principal: Principal, domain: str | None) -> tuple[list[uuid.UUID], str | None]:
    ids = list(principal.domain_ids)
    if domain:
        d = db.execute(
            select(BusinessDomain).where(BusinessDomain.tenant_id == principal.tenant_id, BusinessDomain.code == domain)
        ).scalar_one_or_none()
        if d is None or d.id not in principal.domain_ids:
            raise NotFound("Business domain not found.")
        ids = [d.id]
    return ids, domain


def _rate(won: int, lost: int) -> float | None:
    return round(won / (won + lost), 3) if (won + lost) else None


def usage(db: Session, principal: Principal, days: int, domain: str | None) -> ImpactOut:
    principal.require("view_analytics")
    ids, domain = _scope(db, principal, domain)
    since = datetime.now(UTC) - timedelta(days=days)
    in_scope = and_(Rfp.tenant_id == principal.tenant_id, Rfp.business_domain_id.in_(ids))
    rfps_created = db.execute(select(func.count()).where(in_scope, Rfp.created_at >= since)).scalar_one()
    rfps_submitted = db.execute(select(func.count()).where(in_scope, Rfp.submitted_at >= since)).scalar_one()
    status_counts = [
        Count(key=s, value=n)
        for s, n in db.execute(
            select(Rfp.status, func.count()).where(in_scope, Rfp.archived_at.is_(None)).group_by(Rfp.status)
        ).all()
    ]
    day = 86400.0
    to_extract = db.execute(
        select(func.avg(func.extract("epoch", ExtractionRun.finished_at - Rfp.created_at)))
        .join(Rfp, Rfp.id == ExtractionRun.rfp_id)
        .where(in_scope, Rfp.created_at >= since, ExtractionRun.status == "ready")
    ).scalar_one()
    to_submit = db.execute(
        select(func.avg(func.extract("epoch", Rfp.submitted_at - Rfp.created_at))).where(
            in_scope, Rfp.submitted_at >= since
        )
    ).scalar_one()
    resp_scope = (
        select(SectionResponse.id, SectionResponse.origin, SectionResponse.created_by)
        .join(Section, Section.id == SectionResponse.section_id)
        .join(Rfp, Rfp.id == Section.rfp_id)
        .where(in_scope, SectionResponse.created_at >= since)
        .subquery()
    )
    by_origin = [
        Count(key=o, value=n)
        for o, n in db.execute(select(resp_scope.c.origin, func.count()).group_by(resp_scope.c.origin)).all()
    ]
    answers = int(sum(c.value for c in by_origin))
    reused = db.execute(
        select(func.count(func.distinct(resp_scope.c.id)))
        .select_from(resp_scope)
        .outerjoin(ResponseCitation, ResponseCitation.response_id == resp_scope.c.id)
        .where((ResponseCitation.id.is_not(None)) | (resp_scope.c.origin == "library_seed"))
    ).scalar_one()
    actions = dict(
        db.execute(
            select(ReviewAction.action, func.count())
            .join(Section, Section.id == ReviewAction.section_id)
            .join(Rfp, Rfp.id == Section.rfp_id)
            .where(in_scope, ReviewAction.created_at >= since)
            .group_by(ReviewAction.action)
        ).all()
    )
    # Time in review: each approval paired with the latest earlier submission of the same section.
    rows = db.execute(
        select(ReviewAction.section_id, ReviewAction.action, ReviewAction.created_at)
        .join(Section, Section.id == ReviewAction.section_id)
        .join(Rfp, Rfp.id == Section.rfp_id)
        .where(in_scope, ReviewAction.created_at >= since, ReviewAction.action.in_(("submit", "approve")))
        .order_by(ReviewAction.section_id, ReviewAction.created_at)
    ).all()
    waits: list[float] = []
    last_submit: dict[uuid.UUID, datetime] = {}
    for sid, action, at in rows:
        if action == "submit":
            last_submit[sid] = at
        elif sid in last_submit:
            waits.append((at - last_submit.pop(sid)).total_seconds() / 3600)
    exp = db.execute(
        select(func.count(), func.count(Export.published_item_id))
        .join(Rfp, Rfp.id == Export.rfp_id)
        .where(in_scope, Export.created_at >= since, Export.deleted_at.is_(None))
    ).one()
    ai = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(AiCall.input_tokens + AiCall.output_tokens), 0),
            func.coalesce(func.sum(AiCall.cost_usd), 0),
            func.sum(case((AiCall.provider.in_(("local", "cache")), 1), else_=0)),
            func.sum(case((AiCall.provider.in_(("local", "cache", "anthropic")), 1), else_=0)),
        ).where(
            AiCall.tenant_id == principal.tenant_id,
            AiCall.created_at >= since,
            AiCall.skill != "embed",
            AiCall.business_domain_id.in_(ids),
            AiCall.status == "ok",
        )
    ).one()
    top = db.execute(
        select(User.display_name, func.count())
        .join(resp_scope, resp_scope.c.created_by == User.id)
        .where(resp_scope.c.origin == "human")
        .group_by(User.display_name)
        .order_by(func.count().desc())
        .limit(10)
    ).all()
    return ImpactOut(
        days=days,
        domain=domain,
        rfps_created=rfps_created,
        rfps_submitted=rfps_submitted,
        status_counts=status_counts,
        avg_days_to_extraction=round(float(to_extract) / day, 2) if to_extract is not None else None,
        avg_days_to_submission=round(float(to_submit) / day, 1) if to_submit is not None else None,
        answers_written=answers,
        answers_by_origin=by_origin,
        approvals=int(actions.get("approve", 0)),
        send_backs=int(actions.get("request_changes", 0)),
        avg_hours_in_review=round(sum(waits) / len(waits), 1) if waits else None,
        library_reuse_rate=round(reused / answers, 3) if answers else None,
        exports=int(exp[0]),
        exports_published=int(exp[1]),
        ai_calls=int(ai[0]),
        ai_tokens=int(ai[1]),
        ai_cost_usd=round(float(ai[2]), 4),
        ai_local_share=round(int(ai[3] or 0) / int(ai[4]), 3) if ai[4] else None,
        top_contributors=[Count(key=n, value=c) for n, c in top],
    )


def win_loss(db: Session, principal: Principal, days: int, domain: str | None) -> WinLossOut:
    principal.require("view_analytics")
    ids, domain = _scope(db, principal, domain)
    since = datetime.now(UTC) - timedelta(days=days)
    rows = list(
        db.execute(
            select(Rfp, BusinessDomain.code, RfpScorecard.total)
            .join(BusinessDomain, BusinessDomain.id == Rfp.business_domain_id)
            .outerjoin(RfpScorecard, RfpScorecard.rfp_id == Rfp.id)
            .where(
                Rfp.tenant_id == principal.tenant_id,
                Rfp.business_domain_id.in_(ids),
                Rfp.outcome.is_not(None),
                Rfp.outcome_at >= since,
            )
            .order_by(Rfp.outcome_at.desc())
        ).all()
    )
    types: dict[uuid.UUID, list[str]] = defaultdict(list)
    if rows:
        for rid, code in db.execute(
            select(RfpProposalType.rfp_id, ProposalType.code)
            .join(ProposalType, ProposalType.id == RfpProposalType.proposal_type_id)
            .where(RfpProposalType.rfp_id.in_([r.id for r, _, _ in rows]))
        ).all():
            types[rid].append(code)

    def group(key_of: Any) -> list[Bucket]:
        acc: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
        for rfp, code, _ in rows:
            keys = key_of(rfp, code)
            for k in keys if isinstance(keys, list) else [keys]:
                slot = acc[str(k) if k else "unknown"]
                slot[{"won": 0, "lost": 1, "no_decision": 2}[rfp.outcome or "no_decision"]] += 1
        return sorted(
            (Bucket(key=k, won=v[0], lost=v[1], no_decision=v[2], win_rate=_rate(v[0], v[1])) for k, v in acc.items()),
            key=lambda b: -(b.won + b.lost + b.no_decision),
        )

    total = group(lambda r, c: "all")
    reasons: dict[str, int] = defaultdict(int)
    for rfp, _, _ in rows:
        if rfp.outcome == "lost":
            reasons[rfp.outcome_reason_code or "not recorded"] += 1
    won_scores = [float(t) for r, _, t in rows if r.outcome == "won" and t is not None]
    lost_scores = [float(t) for r, _, t in rows if r.outcome == "lost" and t is not None]

    def quarter(r: Rfp) -> str:
        at = r.outcome_at or r.updated_at
        return f"{at.year}-Q{(at.month - 1) // 3 + 1}"

    return WinLossOut(
        days=days,
        domain=domain,
        totals=total[0] if total else Bucket(key="all", won=0, lost=0, no_decision=0, win_rate=None),
        by_domain=group(lambda r, c: c),
        by_proposal_type=group(lambda r, c: types.get(r.id) or ["none"]),
        by_customer=group(lambda r, c: r.customer)[:15],
        by_competitor=group(lambda r, c: r.outcome_competitor)[:15],
        by_price_position=group(lambda r, c: r.outcome_price_position),
        by_quarter=sorted(group(lambda r, c: quarter(r)), key=lambda b: b.key),
        loss_reasons=sorted((Count(key=k, value=v) for k, v in reasons.items()), key=lambda c: -c.value),
        avg_scorecard_won=round(sum(won_scores) / len(won_scores), 1) if won_scores else None,
        avg_scorecard_lost=round(sum(lost_scores) / len(lost_scores), 1) if lost_scores else None,
        recent=[
            OutcomeRow(
                rfp_id=str(r.id),
                title=r.title,
                customer=r.customer,
                outcome=r.outcome or "",
                reason_code=r.outcome_reason_code,
                competitor=r.outcome_competitor,
                price_position=r.outcome_price_position,
                outcome_at=r.outcome_at,
                scorecard_total=float(t) if t is not None else None,
            )
            for r, _, t in rows[:25]
        ],
    )
