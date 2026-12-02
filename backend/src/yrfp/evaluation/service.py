"""RFP Eval Instructions and bid-fit scorecards (Phase 10, M17; D-100).

Criteria are kept per business domain and versioned: every save creates a new version and the previous one stays
for scorecards that used it. Weights must total exactly 100 %. A domain without criteria gets the Yokogawa default
bid / no-bid set on first use. The scorecard of an RFP rates every pillar on the criterion's range; the total is the
weighted average of the criteria's normalised pillar scores (0-100 %). An AI suggestion (skill ``bid-fit``) can
pre-fill scores with a rationale from the tender summary, requirement and compliance figures; people confirm.
"""

from __future__ import annotations

import json
import uuid
from decimal import Decimal
from typing import Any

from pydantic import Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from yrfp.ai.client import AiClient, AiDocument, AiError, AiRequest, AiUnavailable
from yrfp.audit import service as audit
from yrfp.auth.principal import Principal
from yrfp.core.errors import AppError, Forbidden, NotFound, PreconditionFailed
from yrfp.core.schemas import ApiModel
from yrfp.models import BusinessDomain, Rfp, RfpSummary, Section
from yrfp.models.evaluation import DECISIONS, EvalCriteriaSet, EvalCriterion, EvalPillar, RfpScorecard
from yrfp.rfps import access

DEFAULT_CRITERIA: list[tuple[str, str, int, list[str]]] = [
    ("Technical fit", "How well our products and solutions meet the tender's technical scope.", 25,
     ["Product / solution fit", "Mandatory requirements we comply with", "References in similar projects"]),
    ("Commercial attractiveness", "Value of the opportunity against the effort and the commercial terms.", 20,
     ["Project value", "Payment terms and commercial risk", "Price competitiveness"]),
    ("Execution capability", "Our ability to deliver on time with the people and partners available.", 20,
     ["Resources and schedule", "Local presence and affiliates", "Partners and subcontractors"]),
    ("Strategic value", "Fit with the customer relationship and our market strategy.", 20,
     ["Customer relationship / incumbency", "Market and product strategy", "Future business potential"]),
    ("Risk (high score = low risk)", "Contractual, technical and HSE risks of the project.", 15,
     ["Contract and liability risk", "Technical risk", "HSE and compliance risk"]),
]  # fmt: skip
COLORS = ["#00BCEB", "#003F5C", "#7A5195", "#EF5675", "#FFA600", "#2F9E44", "#5C7CFA", "#868E96"]

SUGGEST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "scores": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "pillar": {"type": "string"},
                    "score": {"type": "integer"},
                    "rationale": {"type": "string"},
                },
                "required": ["pillar", "score", "rationale"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["scores"],
    "additionalProperties": False,
}


# ------------------------------------------------------------------------------------------------ schemas


class PillarIn(ApiModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)


class CriterionIn(ApiModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    weight: Decimal = Field(ge=0, le=100, decimal_places=2)
    min_score: int = Field(default=0, ge=0, le=100)
    max_score: int = Field(default=10, ge=1, le=100)
    color: str = Field(default="#00BCEB", pattern=r"^#[0-9A-Fa-f]{6}$")
    pillars: list[PillarIn] = Field(min_length=1, max_length=20)


class CriteriaIn(ApiModel):
    criteria: list[CriterionIn] = Field(min_length=1, max_length=20)
    note: str | None = Field(default=None, max_length=500)


class PillarOut(ApiModel):
    id: str
    name: str
    description: str | None


class CriterionOut(ApiModel):
    id: str
    name: str
    description: str | None
    weight: float
    min_score: int
    max_score: int
    color: str
    pillars: list[PillarOut]


class CriteriaSetOut(ApiModel):
    id: str
    domain_code: str
    version_no: int
    is_current: bool
    note: str | None
    created_at: str
    criteria: list[CriterionOut]
    can_edit: bool


class PillarScore(ApiModel):
    score: int | None = None
    rationale: str | None = Field(default=None, max_length=2000)
    source: str = "human"


class ScorecardIn(ApiModel):
    version: int
    scores: dict[str, PillarScore] = Field(default_factory=dict, max_length=200)
    decision: str = "undecided"
    notes: str | None = Field(default=None, max_length=4000)
    use_current_criteria: bool = False


class ScorecardOut(ApiModel):
    rfp_id: str
    criteria: CriteriaSetOut
    scores: dict[str, PillarScore]
    criterion_totals: dict[str, float | None]
    total: float | None
    complete: bool
    decision: str
    notes: str | None
    ai_model: str | None
    version: int
    newer_criteria: bool
    can_edit: bool


# ------------------------------------------------------------------------------------------------ criteria


def _domain(db: Session, principal: Principal, code: str) -> BusinessDomain:
    d = db.execute(
        select(BusinessDomain).where(BusinessDomain.tenant_id == principal.tenant_id, BusinessDomain.code == code)
    ).scalar_one_or_none()
    if d is None or not principal.has_domain(d.id):
        raise NotFound("Business domain not found.")
    return d


def _create_set(
    db: Session, tenant_id: uuid.UUID, domain_id: uuid.UUID, criteria: list[CriterionIn], note: str | None,
    user_id: uuid.UUID | None,
) -> EvalCriteriaSet:  # fmt: skip
    last = db.execute(
        select(func.coalesce(func.max(EvalCriteriaSet.version_no), 0)).where(
            EvalCriteriaSet.tenant_id == tenant_id, EvalCriteriaSet.business_domain_id == domain_id
        )
    ).scalar_one()
    db.execute(
        update(EvalCriteriaSet)
        .where(EvalCriteriaSet.tenant_id == tenant_id, EvalCriteriaSet.business_domain_id == domain_id)
        .values(is_current=False)
    )
    db.flush()
    s = EvalCriteriaSet(
        tenant_id=tenant_id, business_domain_id=domain_id, version_no=last + 1, is_current=True, note=note,
        created_by=user_id,
    )  # fmt: skip
    db.add(s)
    db.flush()
    for i, c in enumerate(criteria):
        crit = EvalCriterion(
            set_id=s.id, name=c.name.strip(), description=c.description, weight=c.weight, min_score=c.min_score,
            max_score=c.max_score, color=c.color, sort_order=i,
        )  # fmt: skip
        db.add(crit)
        db.flush()
        for j, p in enumerate(c.pillars):
            db.add(EvalPillar(criterion_id=crit.id, name=p.name.strip(), description=p.description, sort_order=j))
    db.flush()
    return s


def default_criteria() -> list[CriterionIn]:
    return [
        CriterionIn(
            name=n,
            description=d,
            weight=Decimal(w),
            color=COLORS[i % len(COLORS)],
            pillars=[PillarIn(name=p) for p in pillars],
        )
        for i, (n, d, w, pillars) in enumerate(DEFAULT_CRITERIA)
    ]


def current_set(db: Session, tenant_id: uuid.UUID, domain_id: uuid.UUID) -> EvalCriteriaSet:
    s = db.execute(
        select(EvalCriteriaSet).where(
            EvalCriteriaSet.tenant_id == tenant_id,
            EvalCriteriaSet.business_domain_id == domain_id,
            EvalCriteriaSet.is_current.is_(True),
        )
    ).scalar_one_or_none()
    if s is None:
        s = _create_set(db, tenant_id, domain_id, default_criteria(), "Yokogawa default bid / no-bid criteria", None)
        db.commit()
    return s


def set_out(db: Session, principal: Principal, s: EvalCriteriaSet) -> CriteriaSetOut:
    domain = db.get(BusinessDomain, s.business_domain_id)
    crits = list(
        db.execute(
            select(EvalCriterion).where(EvalCriterion.set_id == s.id).order_by(EvalCriterion.sort_order)
        ).scalars()
    )
    pillars: dict[uuid.UUID, list[EvalPillar]] = {}
    if crits:
        for p in db.execute(
            select(EvalPillar).where(EvalPillar.criterion_id.in_([c.id for c in crits])).order_by(EvalPillar.sort_order)
        ).scalars():
            pillars.setdefault(p.criterion_id, []).append(p)
    return CriteriaSetOut(
        id=str(s.id),
        domain_code=domain.code if domain else "?",
        version_no=s.version_no,
        is_current=s.is_current,
        note=s.note,
        created_at=s.created_at.isoformat(),
        can_edit=principal.can("manage_settings") and principal.has_domain(s.business_domain_id),
        criteria=[
            CriterionOut(
                id=str(c.id),
                name=c.name,
                description=c.description,
                weight=float(c.weight),
                min_score=c.min_score,
                max_score=c.max_score,
                color=c.color,
                pillars=[
                    PillarOut(id=str(p.id), name=p.name, description=p.description) for p in pillars.get(c.id, [])
                ],
            )
            for c in crits
        ],
    )


def get_criteria(db: Session, principal: Principal, domain_code: str) -> CriteriaSetOut:
    d = _domain(db, principal, domain_code)
    return set_out(db, principal, current_set(db, principal.tenant_id, d.id))


def versions(db: Session, principal: Principal, domain_code: str) -> list[CriteriaSetOut]:
    d = _domain(db, principal, domain_code)
    current_set(db, principal.tenant_id, d.id)
    rows = db.execute(
        select(EvalCriteriaSet)
        .where(EvalCriteriaSet.tenant_id == principal.tenant_id, EvalCriteriaSet.business_domain_id == d.id)
        .order_by(EvalCriteriaSet.version_no.desc())
    ).scalars()
    return [set_out(db, principal, s) for s in rows]


def save_criteria(db: Session, principal: Principal, domain_code: str, body: CriteriaIn) -> CriteriaSetOut:
    if not principal.can("manage_settings"):
        raise Forbidden("Only Admins can change the evaluation criteria.", code="forbidden")
    d = _domain(db, principal, domain_code)
    total = sum((c.weight for c in body.criteria), Decimal(0))
    if abs(total - Decimal(100)) > Decimal("0.01"):
        raise AppError(f"The criteria weights must total 100 % (now {total} %).", code="weights_not_100")
    names = [c.name.strip().lower() for c in body.criteria]
    if len(set(names)) != len(names):
        raise AppError("Criteria names must be unique.", code="duplicate_criteria")
    for c in body.criteria:
        if c.min_score >= c.max_score:
            raise AppError(f"'{c.name}': the minimum score must be below the maximum.", code="score_range")
    before = current_set(db, principal.tenant_id, d.id)
    s = _create_set(db, principal.tenant_id, d.id, body.criteria, body.note, principal.user_id)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="eval_criteria.update",
        entity_type="eval_criteria_set",
        entity_id=s.id,
        business_domain_id=d.id,
        before={"version": before.version_no},
        after={"version": s.version_no, "criteria": {c.name: float(c.weight) for c in body.criteria}},
        request_id=principal.request_id,
        ip_hash=principal.ip_hash,
    )
    db.commit()
    return set_out(db, principal, s)


# ------------------------------------------------------------------------------------------------ scorecard


def _structure(db: Session, set_id: uuid.UUID) -> list[tuple[EvalCriterion, list[EvalPillar]]]:
    crits = list(
        db.execute(
            select(EvalCriterion).where(EvalCriterion.set_id == set_id).order_by(EvalCriterion.sort_order)
        ).scalars()
    )
    out = []
    for c in crits:
        ps = list(
            db.execute(
                select(EvalPillar).where(EvalPillar.criterion_id == c.id).order_by(EvalPillar.sort_order)
            ).scalars()
        )
        out.append((c, ps))
    return out


def compute(structure: list[tuple[EvalCriterion, list[EvalPillar]]], scores: dict[str, Any]) -> tuple[
    dict[str, float | None], float | None, bool
]:  # fmt: skip
    """Per criterion: mean of (score - min) / (max - min) over scored pillars, in %; total = weighted mean of the
    scored criteria (weights renormalised). Complete when every pillar has a score."""
    per: dict[str, float | None] = {}
    weighted, weights, complete = 0.0, 0.0, True
    for c, ps in structure:
        vals = []
        for p in ps:
            sc = (scores.get(str(p.id)) or {}).get("score")
            if sc is None:
                complete = False
                continue
            vals.append((min(max(int(sc), c.min_score), c.max_score) - c.min_score) / (c.max_score - c.min_score))
        if vals:
            pct = 100 * sum(vals) / len(vals)
            per[str(c.id)] = round(pct, 1)
            weighted += float(c.weight) * pct
            weights += float(c.weight)
        else:
            per[str(c.id)] = None
    total = round(weighted / weights, 1) if weights else None
    return per, total, complete and bool(structure)


def _scorecard_row(db: Session, rfp: Rfp) -> RfpScorecard | None:
    return db.get(RfpScorecard, rfp.id)


def scorecard_out(db: Session, principal: Principal, rfp: Rfp, row: RfpScorecard | None) -> ScorecardOut:
    current = current_set(db, rfp.tenant_id, rfp.business_domain_id)
    set_id = row.set_id if row else current.id
    s = db.get(EvalCriteriaSet, set_id)
    assert s is not None
    structure = _structure(db, s.id)
    scores = dict(row.scores) if row else {}
    per, total, complete = compute(structure, scores)
    return ScorecardOut(
        rfp_id=str(rfp.id),
        criteria=set_out(db, principal, s),
        scores={k: PillarScore.model_validate(v) for k, v in scores.items()},
        criterion_totals=per,
        total=total,
        complete=complete,
        decision=row.decision if row else "undecided",
        notes=row.notes if row else None,
        ai_model=row.ai_model if row else None,
        version=row.version if row else 0,
        newer_criteria=s.id != current.id,
        can_edit=access.can_manage(principal, rfp) and rfp.archived_at is None,
    )


def get_scorecard(db: Session, principal: Principal, rfp_id: uuid.UUID) -> ScorecardOut:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    return scorecard_out(db, principal, rfp, _scorecard_row(db, rfp))


def save_scorecard(db: Session, principal: Principal, rfp_id: uuid.UUID, body: ScorecardIn) -> ScorecardOut:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    if body.decision not in DECISIONS:
        raise AppError("Unknown decision.", code="invalid_decision")
    row = _scorecard_row(db, rfp)
    if (row.version if row else 0) != body.version:
        raise PreconditionFailed()
    current = current_set(db, rfp.tenant_id, rfp.business_domain_id)
    set_id = current.id if (row is None or body.use_current_criteria) else row.set_id
    structure = _structure(db, set_id)
    pillar_ids = {str(p.id): c for c, ps in structure for p in ps}
    scores: dict[str, Any] = {}
    for pid, ps_in in body.scores.items():
        crit = pillar_ids.get(pid)
        if crit is None:
            continue  # pillars of an older criteria version are dropped when switching
        if ps_in.score is not None and not (crit.min_score <= ps_in.score <= crit.max_score):
            raise AppError(f"Scores for '{crit.name}' must be between {crit.min_score} and {crit.max_score}.",
                           code="score_out_of_range")  # fmt: skip
        scores[pid] = ps_in.model_dump(by_alias=True)
    _per, total, _ = compute(structure, scores)
    before = {
        "total": float(row.total) if row and row.total is not None else None,
        "decision": row.decision if row else None,
    }
    if row is None:
        row = RfpScorecard(rfp_id=rfp.id, set_id=set_id, version=0)
        db.add(row)
    row.set_id, row.scores, row.decision, row.notes = set_id, scores, body.decision, body.notes
    row.total = Decimal(str(total)) if total is not None else None
    row.version += 1
    row.updated_by = principal.user_id
    row.updated_at = func.now()
    audit.record(
        db, tenant_id=rfp.tenant_id, actor=principal, action="rfp.scorecard", entity_type="rfp", entity_id=rfp.id,
        business_domain_id=rfp.business_domain_id, before=before, after={"total": total, "decision": body.decision},
        request_id=principal.request_id, ip_hash=principal.ip_hash,
    )  # fmt: skip
    db.commit()
    db.expire_all()
    return scorecard_out(db, principal, rfp, _scorecard_row(db, rfp))


def suggest(db: Session, principal: Principal, ai: AiClient, rfp_id: uuid.UUID) -> ScorecardOut:
    """AI pre-fills pillars nobody scored yet (source "ai"); human scores are never overwritten."""
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    row = _scorecard_row(db, rfp)
    current = current_set(db, rfp.tenant_id, rfp.business_domain_id)
    set_id = row.set_id if row else current.id
    structure = _structure(db, set_id)
    labels: dict[str, tuple[EvalCriterion, EvalPillar]] = {}
    lines = []
    for c, ps in structure:
        lines.append(f"Criterion: {c.name} (score {c.min_score}-{c.max_score}) - {c.description or ''}")
        for p in ps:
            label = f"P{len(labels) + 1}"
            labels[label] = (c, p)
            lines.append(f"  [{label}] {p.name}")
    summary = db.get(RfpSummary, rfp.id)
    sections = list(db.execute(select(Section).where(Section.rfp_id == rfp.id, Section.deleted_at.is_(None))).scalars())
    leaves = [s for s in sections if s.node_kind == "leaf" and s.node_role == "requirement"]
    facts = {
        "title": rfp.title,
        "customer": rfp.customer,
        "requirements": len(leaves),
        "mandatory": sum(1 for s in leaves if s.required_level == "mandatory"),
        "answered_or_approved": sum(1 for s in leaves if (s.status or "") not in ("", "pending", "failed")),
    }
    summary_text = json.dumps(summary.data, ensure_ascii=False)[:6000] if summary and summary.data else "(no summary)"
    domain = db.get(BusinessDomain, rfp.business_domain_id)
    try:
        result = ai.complete(
            db,
            AiRequest(
                skill="bid-fit",
                tier="standard",
                system=(
                    "You help a Yokogawa bid team decide whether to bid. Score each pillar on its criterion's range "
                    "using only the tender summary and figures supplied; when the sources say nothing, give the middle "
                    "of the range and say so. One short rationale per pillar. Never invent facts."
                ),
                instruction="Score every pillar by its label (P1, P2, ...).",
                documents=[
                    AiDocument(label="CRITERIA", title="Criteria and pillars", text="\n".join(lines)),
                    AiDocument(label="RFP", title=rfp.title, text=json.dumps(facts) + "\n" + summary_text),
                ],
                json_schema=SUGGEST_SCHEMA,
                max_tokens=2500,
                tenant_id=rfp.tenant_id,
                rfp_id=rfp.id,
                user_id=principal.user_id,
                business_domain_id=rfp.business_domain_id,
                business_domain_code=domain.code if domain else None,
            ),
        )
    except AiUnavailable as exc:
        raise AppError(str(exc), code="ai_disabled") from exc
    except AiError as exc:
        raise AppError(exc.detail or "The AI suggestion failed.", code=exc.code) from exc
    scores = dict(row.scores) if row else {}
    for item in (result.data or {}).get("scores", []):
        hit = labels.get(str(item.get("pillar", "")).strip())
        if hit is None:
            continue
        crit, pillar = hit
        if (scores.get(str(pillar.id)) or {}).get("source") == "human":
            continue
        sc = min(max(int(item.get("score") or crit.min_score), crit.min_score), crit.max_score)
        scores[str(pillar.id)] = {"score": sc, "rationale": str(item.get("rationale") or "")[:2000], "source": "ai"}
    _per, total, _ = compute(structure, scores)
    if row is None:
        row = RfpScorecard(rfp_id=rfp.id, set_id=set_id, version=0, decision="undecided")
        db.add(row)
    row.scores, row.ai_model, row.version = scores, result.model, row.version + 1
    row.total = Decimal(str(total)) if total is not None else None
    row.updated_by = principal.user_id
    row.updated_at = func.now()
    audit.record(
        db, tenant_id=rfp.tenant_id, actor=principal, action="rfp.scorecard_suggest", entity_type="rfp",
        entity_id=rfp.id, business_domain_id=rfp.business_domain_id, after={"total": total, "model": result.model},
        request_id=principal.request_id, ip_hash=principal.ip_hash,
    )  # fmt: skip
    db.commit()
    db.expire_all()
    return scorecard_out(db, principal, rfp, _scorecard_row(db, rfp))
