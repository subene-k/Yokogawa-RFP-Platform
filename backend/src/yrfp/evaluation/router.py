"""Phase 10 API: RFP Eval Instructions (criteria per domain, versioned), bid-fit scorecards, analytics."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from yrfp.ai.client import get_ai_client
from yrfp.analytics import service as analytics
from yrfp.auth.deps import AppSettings, CurrentPrincipal, DbSession
from yrfp.evaluation import service as svc
from yrfp.evaluation.service import CriteriaIn, CriteriaSetOut, ScorecardIn, ScorecardOut

router = APIRouter(tags=["evaluation"])


@router.get("/eval-criteria", response_model=CriteriaSetOut)
def get_criteria(
    principal: CurrentPrincipal, db: DbSession, domain: Annotated[str, Query(min_length=1, max_length=16)]
) -> CriteriaSetOut:
    """Current criteria of a domain (the Yokogawa default set is created on first use)."""
    return svc.get_criteria(db, principal, domain)


@router.get("/eval-criteria/versions", response_model=list[CriteriaSetOut])
def criteria_versions(
    principal: CurrentPrincipal, db: DbSession, domain: Annotated[str, Query(min_length=1, max_length=16)]
) -> list[CriteriaSetOut]:
    return svc.versions(db, principal, domain)


@router.put("/eval-criteria", response_model=CriteriaSetOut)
def save_criteria(
    body: CriteriaIn,
    principal: CurrentPrincipal,
    db: DbSession,
    domain: Annotated[str, Query(min_length=1, max_length=16)],
) -> CriteriaSetOut:
    """Save as a new version (``manage_settings``); weights must total 100 %. Audited."""
    return svc.save_criteria(db, principal, domain, body)


@router.get("/rfps/{rfp_id}/scorecard", response_model=ScorecardOut)
def get_scorecard(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> ScorecardOut:
    return svc.get_scorecard(db, principal, rfp_id)


@router.put("/rfps/{rfp_id}/scorecard", response_model=ScorecardOut)
def save_scorecard(rfp_id: uuid.UUID, body: ScorecardIn, principal: CurrentPrincipal, db: DbSession) -> ScorecardOut:
    """Scores per pillar, decision and notes (RFP owner / RFP managers). Audited."""
    return svc.save_scorecard(db, principal, rfp_id, body)


@router.post("/rfps/{rfp_id}/scorecard/suggest", response_model=ScorecardOut)
def suggest_scorecard(
    rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> ScorecardOut:
    """AI pre-fills pillars nobody scored yet (skill bid-fit, standard tier: local model in hybrid mode)."""
    return svc.suggest(db, principal, get_ai_client(settings), rfp_id)


@router.get("/analytics/usage", response_model=analytics.ImpactOut)
def usage(
    principal: CurrentPrincipal,
    db: DbSession,
    days: Annotated[int, Query(ge=1, le=730)] = 90,
    domain: Annotated[str | None, Query(max_length=16)] = None,
) -> analytics.ImpactOut:
    """Usage & Impact (``view_analytics``): real figures from the platform's records only."""
    return analytics.usage(db, principal, days, domain)


@router.get("/analytics/win-loss", response_model=analytics.WinLossOut)
def win_loss(
    principal: CurrentPrincipal,
    db: DbSession,
    days: Annotated[int, Query(ge=1, le=3650)] = 365,
    domain: Annotated[str | None, Query(max_length=16)] = None,
) -> analytics.WinLossOut:
    """Win-Loss (``view_analytics``) from recorded outcomes; win rate = won / (won + lost)."""
    return analytics.win_loss(db, principal, days, domain)
