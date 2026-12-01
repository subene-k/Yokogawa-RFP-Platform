"""Proposal types (DES-Blending, DES-TMS, RSBM ...) and the domains an RFP belongs to.

An RFP has a fixed *lead* domain (``rfps.business_domain_id``) and one or more proposal types. Its domains are the
lead domain plus the domain of every selected type, so a joint DES + RSBM tender is visible in both domains
(subject to the usual team rules in ``rfps.access``).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from yrfp.audit import service as audit
from yrfp.auth.deps import CurrentPrincipal, DbSession, require_permission
from yrfp.auth.principal import Principal
from yrfp.core.errors import AppError, Conflict, NotFound
from yrfp.models import BusinessDomain, ProposalType, Rfp, RfpProposalType
from yrfp.rfps.schemas import (
    DomainBrief,
    ProposalTypeBrief,
    ProposalTypeCreate,
    ProposalTypeOut,
    ProposalTypeUpdate,
)

TypeRow = tuple[ProposalType, BusinessDomain]


# ------------------------------------------------------------------ queries used by the RFP service


def resolve_codes(db: Session, principal: Principal, codes: Iterable[str]) -> list[TypeRow]:
    """Active types for the given codes, each in one of the caller's domains. Unknown = not permitted."""
    wanted = sorted({c.strip().upper() for c in codes if c and c.strip()})
    if not wanted:
        return []
    rows = db.execute(
        select(ProposalType, BusinessDomain)
        .join(BusinessDomain, BusinessDomain.id == ProposalType.business_domain_id)
        .where(
            ProposalType.tenant_id == principal.tenant_id,
            ProposalType.code.in_(wanted),
            ProposalType.is_active.is_(True),
            BusinessDomain.is_active.is_(True),
        )
        .order_by(ProposalType.sort_order, ProposalType.code)
    ).all()
    found = {pt.code for pt, _ in rows}
    if found != set(wanted) or any(not principal.has_domain(d.id) for _, d in rows):
        raise AppError(
            "You do not have access to one or more of the selected proposal types.",
            code="proposal_type_not_permitted",
        )
    return [(pt, d) for pt, d in rows]


def active_types_for_domain(db: Session, tenant_id: uuid.UUID, domain_id: uuid.UUID) -> list[TypeRow]:
    return [
        (pt, d)
        for pt, d in db.execute(
            select(ProposalType, BusinessDomain)
            .join(BusinessDomain, BusinessDomain.id == ProposalType.business_domain_id)
            .where(
                ProposalType.tenant_id == tenant_id,
                ProposalType.business_domain_id == domain_id,
                ProposalType.is_active.is_(True),
            )
            .order_by(ProposalType.sort_order)
        ).all()
    ]


def types_for_rfps(db: Session, rfp_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[TypeRow]]:
    out: dict[uuid.UUID, list[TypeRow]] = {i: [] for i in rfp_ids}
    if not rfp_ids:
        return out
    rows = db.execute(
        select(RfpProposalType.rfp_id, ProposalType, BusinessDomain)
        .join(ProposalType, ProposalType.id == RfpProposalType.proposal_type_id)
        .join(BusinessDomain, BusinessDomain.id == ProposalType.business_domain_id)
        .where(RfpProposalType.rfp_id.in_(list(rfp_ids)))
        .order_by(ProposalType.sort_order, ProposalType.code)
    ).all()
    for rfp_id, pt, d in rows:
        out[rfp_id].append((pt, d))
    return out


def rfp_domain_ids(db: Session, rfp: Rfp) -> set[uuid.UUID]:
    """Lead domain plus the domain of every selected proposal type."""
    ids = {rfp.business_domain_id}
    ids.update(d.id for _, d in types_for_rfps(db, [rfp.id])[rfp.id])
    return ids


def brief(pt: ProposalType, d: BusinessDomain) -> ProposalTypeBrief:
    return ProposalTypeBrief(id=str(pt.id), code=pt.code, name=pt.name, domain_code=d.code)


def domain_briefs(lead: BusinessDomain, types: list[TypeRow]) -> list[DomainBrief]:
    seen: dict[uuid.UUID, BusinessDomain] = {lead.id: lead}
    for _, d in types:
        seen.setdefault(d.id, d)
    return [DomainBrief(id=str(d.id), code=d.code, name=d.name) for d in seen.values()]


def set_rfp_types(db: Session, rfp: Rfp, types: list[TypeRow], actor_id: uuid.UUID) -> None:
    db.query(RfpProposalType).filter(RfpProposalType.rfp_id == rfp.id).delete()
    db.flush()
    for pt, _ in types:
        db.add(RfpProposalType(rfp_id=rfp.id, proposal_type_id=pt.id, added_by=actor_id))


# ------------------------------------------------------------------ API: catalogue (admins edit it)

router = APIRouter(prefix="/proposal-types", tags=["proposal-types"])


def _out(pt: ProposalType, d: BusinessDomain) -> ProposalTypeOut:
    return ProposalTypeOut(
        **brief(pt, d).model_dump(),
        description=pt.description,
        ai_context=pt.ai_context,
        sort_order=pt.sort_order,
        is_active=pt.is_active,
    )


@router.get("", response_model=list[ProposalTypeOut])
def list_proposal_types(
    principal: CurrentPrincipal,
    db: DbSession,
    include_inactive: Annotated[bool, Query(alias="includeInactive")] = False,
) -> list[ProposalTypeOut]:
    """Types in the caller's domains. Admins (``manage_settings``) see every domain and may include inactive."""
    stmt = (
        select(ProposalType, BusinessDomain)
        .join(BusinessDomain, BusinessDomain.id == ProposalType.business_domain_id)
        .where(ProposalType.tenant_id == principal.tenant_id, BusinessDomain.is_active.is_(True))
    )
    admin = principal.can("manage_settings")
    if not admin:
        stmt = stmt.where(principal.domain_filter(ProposalType.business_domain_id))
    if not (admin and include_inactive):
        stmt = stmt.where(ProposalType.is_active.is_(True))
    rows = db.execute(stmt.order_by(ProposalType.sort_order, ProposalType.code)).all()
    return [_out(pt, d) for pt, d in rows]


@router.post(
    "", response_model=ProposalTypeOut, status_code=201, dependencies=[Depends(require_permission("manage_settings"))]
)
def create_proposal_type(body: ProposalTypeCreate, principal: CurrentPrincipal, db: DbSession) -> ProposalTypeOut:
    domain = db.execute(
        select(BusinessDomain).where(
            BusinessDomain.tenant_id == principal.tenant_id, BusinessDomain.code == body.domain_code.strip().upper()
        )
    ).scalar_one_or_none()
    if domain is None:
        raise AppError("Unknown business domain.", code="unknown_domain")
    code = body.code.strip().upper()
    if db.execute(
        select(ProposalType.id).where(ProposalType.tenant_id == principal.tenant_id, ProposalType.code == code)
    ).first():
        raise Conflict("A proposal type with this code already exists.", code="duplicate_code")
    pt = ProposalType(
        tenant_id=principal.tenant_id,
        business_domain_id=domain.id,
        code=code,
        name=body.name.strip(),
        description=body.description,
        ai_context=body.ai_context,
        sort_order=body.sort_order,
    )
    db.add(pt)
    db.flush()
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="proposal_type.create",
        entity_type="proposal_type",
        entity_id=pt.id,
        business_domain_id=domain.id,
        after={"code": code, "name": pt.name},
    )
    db.commit()
    return _out(pt, domain)


@router.patch(
    "/{type_id}", response_model=ProposalTypeOut, dependencies=[Depends(require_permission("manage_settings"))]
)
def update_proposal_type(
    type_id: uuid.UUID, body: ProposalTypeUpdate, principal: CurrentPrincipal, db: DbSession
) -> ProposalTypeOut:
    row = db.execute(
        select(ProposalType, BusinessDomain)
        .join(BusinessDomain, BusinessDomain.id == ProposalType.business_domain_id)
        .where(ProposalType.id == type_id, ProposalType.tenant_id == principal.tenant_id)
    ).first()
    if row is None:
        raise NotFound()
    pt, domain = row
    changes = body.model_dump(exclude_unset=True)
    before = {k: getattr(pt, k) for k in changes}
    for field, value in changes.items():
        if value is None and field in ("name", "sort_order", "is_active"):
            continue
        setattr(pt, field, value.strip() if isinstance(value, str) and field == "name" else value)
    after = {k: getattr(pt, k) for k in changes}
    if after != before:
        audit.record(
            db,
            tenant_id=principal.tenant_id,
            actor=principal,
            action="proposal_type.update",
            entity_type="proposal_type",
            entity_id=pt.id,
            business_domain_id=domain.id,
            before={k: before[k] for k in changes if before[k] != after[k] and k != "ai_context"},
            after={k: after[k] for k in changes if before[k] != after[k] and k != "ai_context"},
        )
    db.commit()
    return _out(pt, domain)


# ------------------------------------------------------------------ AI context

# Used only when an RFP has no proposal type yet (RFPs created before types existed).
DOMAIN_FALLBACK_CONTEXT = {
    "RSBM": "Yokogawa RSBM: process control and safety systems (DCS such as CENTUM VP, SIS such as ProSafe-RS, "
    "engineering, FAT/SAT, lifecycle services).",
    "DES": "Yokogawa DES: terminal management / terminal automation, blending, movement monitoring and "
    "supply-chain software solutions.",
}


def business_context(db: Session, rfp: Rfp) -> tuple[str, list[str]]:
    """Text describing the selected proposal types for AI prompts, and the type names (for instructions)."""
    types = types_for_rfps(db, [rfp.id])[rfp.id]
    if not types:
        lead = db.get(BusinessDomain, rfp.business_domain_id)
        return DOMAIN_FALLBACK_CONTEXT.get(lead.code if lead else "", ""), []
    lines = [f"- {pt.name} ({d.code}): {pt.ai_context or pt.description or pt.name}" for pt, d in types]
    head = "Proposal type(s) selected for this RFP:" if len(types) > 1 else "Proposal type selected for this RFP:"
    if len({d.id for _, d in types}) > 1:
        head = "Joint tender across business domains. " + head
    return head + "\n" + "\n".join(lines), [pt.name for pt, _ in types]
