"""AI usage and token utilisation (D-090): content-free figures from ``ai_calls`` for one tenant.

Shows how much ran on the local model (free) versus Claude (billed), answers served from the gateway cache, tokens in /
out / cache-read per skill, model and day, cost, failures, and today's spend against the daily budget.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import Integer, case, cast, func, literal, select

from yrfp.auth.deps import AppSettings, CurrentPrincipal, DbSession
from yrfp.core.schemas import ApiModel
from yrfp.models import AiCall

router = APIRouter(prefix="/ai", tags=["ai"])


class UsageRow(ApiModel):
    key: str
    calls: int
    failed: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cost_usd: float
    avg_latency_ms: int


class UsageOut(ApiModel):
    days: int
    since: datetime
    totals: UsageRow
    local_share: float | None
    by_provider: list[UsageRow]
    by_skill: list[UsageRow]
    by_model: list[UsageRow]
    by_day: list[UsageRow]
    today_cost_usd: float
    daily_budget_usd: float
    recent_errors: list[dict[str, Any]]


def _rows(db: DbSession, tenant: Any, since: datetime, group: Any) -> list[UsageRow]:
    q = (
        select(
            group.label("key"),
            func.count().label("calls"),
            func.sum(case((AiCall.status != "ok", 1), else_=0)).label("failed"),
            func.coalesce(func.sum(AiCall.input_tokens), 0),
            func.coalesce(func.sum(AiCall.output_tokens), 0),
            func.coalesce(func.sum(AiCall.cache_read_tokens), 0),
            func.coalesce(func.sum(AiCall.cost_usd), 0),
            cast(func.coalesce(func.avg(AiCall.latency_ms), 0), Integer),
        )
        .where(AiCall.tenant_id == tenant, AiCall.created_at >= since, AiCall.skill != "embed")
        .group_by(group)
        .order_by(func.count().desc())
    )
    return [
        UsageRow(
            key=str(k or "unknown"),
            calls=int(c),
            failed=int(f or 0),
            input_tokens=int(i),
            output_tokens=int(o),
            cache_read_tokens=int(cr),
            cost_usd=round(float(cost), 4),
            avg_latency_ms=int(lat or 0),
        )
        for k, c, f, i, o, cr, cost, lat in db.execute(q).all()
    ]


@router.get("/usage", response_model=UsageOut)
def usage(
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    days: int = Query(default=30, ge=1, le=365),
) -> UsageOut:
    """Token utilisation (Admin / Manager: ``view_analytics``). Embedding calls are excluded (no tokens, local)."""
    principal.require("view_analytics")
    since = datetime.now(UTC) - timedelta(days=days)
    tenant = principal.tenant_id
    provider = func.coalesce(AiCall.provider, "none")
    by_provider = _rows(db, tenant, since, provider)
    totals = _rows(db, tenant, since, literal("all"))
    total = totals[0] if totals else UsageRow(key="all", calls=0, failed=0, input_tokens=0, output_tokens=0,
                                              cache_read_tokens=0, cost_usd=0.0, avg_latency_ms=0)  # fmt: skip
    answered = sum(r.calls - r.failed for r in by_provider if r.key in ("local", "anthropic", "cache"))
    local = sum(r.calls - r.failed for r in by_provider if r.key in ("local", "cache"))
    day = func.to_char(func.date_trunc("day", AiCall.created_at), "YYYY-MM-DD")
    start_today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    today = db.execute(
        select(func.coalesce(func.sum(AiCall.cost_usd), 0)).where(
            AiCall.tenant_id == tenant, AiCall.created_at >= start_today
        )
    ).scalar_one()
    errors = db.execute(
        select(AiCall.created_at, AiCall.skill, AiCall.provider, AiCall.error_code)
        .where(AiCall.tenant_id == tenant, AiCall.created_at >= since, AiCall.status != "ok")
        .order_by(AiCall.created_at.desc())
        .limit(10)
    ).all()
    return UsageOut(
        days=days,
        since=since,
        totals=total,
        local_share=round(local / answered, 3) if answered else None,
        by_provider=by_provider,
        by_skill=_rows(db, tenant, since, AiCall.skill),
        by_model=_rows(db, tenant, since, func.coalesce(AiCall.model, "none")),
        by_day=sorted(_rows(db, tenant, since, day), key=lambda r: r.key),
        today_cost_usd=round(float(today), 4),
        daily_budget_usd=float(settings.ai_daily_budget_usd),
        recent_errors=[
            {"at": at.isoformat(), "skill": sk, "provider": pv, "error": code} for at, sk, pv, code in errors
        ],
    )
