"""Who may see and change an RFP. All checks are server-side and expressed in SQL where they filter lists.

Visibility  = one of the RFP's domains (lead domain or the domain of a selected proposal type) is one of the
              caller's business domains
              AND (caller has ``view_all_rfps`` OR caller is a member of the RFP team).
Management  = visibility AND (caller is the RFP owner OR caller has ``manage_rfps``).
Anything not visible is reported as 404 (no existence leak across domains or teams).
"""

from __future__ import annotations

import uuid

from sqlalchemy import ColumnElement, exists, or_, select
from sqlalchemy.orm import Session

from yrfp.auth.principal import Principal
from yrfp.core.errors import Forbidden, NotFound
from yrfp.models import ProposalType, Rfp, RfpMember, RfpProposalType


def domain_match(principal: Principal) -> ColumnElement[bool]:
    """The RFP's lead domain, or the domain of any of its proposal types, is one of the caller's domains."""
    via_type = exists(
        select(RfpProposalType.rfp_id)
        .join(ProposalType, ProposalType.id == RfpProposalType.proposal_type_id)
        .where(RfpProposalType.rfp_id == Rfp.id, principal.domain_filter(ProposalType.business_domain_id))
    )
    return or_(principal.domain_filter(Rfp.business_domain_id), via_type)


def visibility_filter(principal: Principal) -> ColumnElement[bool]:
    in_domain = domain_match(principal)
    if principal.can("view_all_rfps"):
        return in_domain & (Rfp.tenant_id == principal.tenant_id)
    is_member = exists(
        select(RfpMember.rfp_id).where(RfpMember.rfp_id == Rfp.id, RfpMember.user_id == principal.user_id)
    )
    return in_domain & (Rfp.tenant_id == principal.tenant_id) & or_(is_member, Rfp.owner_user_id == principal.user_id)


def get_visible_rfp(db: Session, principal: Principal, rfp_id: uuid.UUID, *, for_update: bool = False) -> Rfp:
    stmt = select(Rfp).where(Rfp.id == rfp_id, visibility_filter(principal))
    if for_update:
        stmt = stmt.with_for_update()
    rfp = db.execute(stmt).scalar_one_or_none()
    if rfp is None:
        raise NotFound()
    return rfp


def can_manage(principal: Principal, rfp: Rfp) -> bool:
    return rfp.owner_user_id == principal.user_id or principal.can("manage_rfps")


def require_manage(principal: Principal, rfp: Rfp) -> None:
    if not can_manage(principal, rfp):
        raise Forbidden("Only the RFP owner or a user who manages RFPs can do this.", code="not_rfp_manager")


def require_not_archived(rfp: Rfp) -> None:
    if rfp.archived_at is not None:
        from yrfp.core.errors import Conflict

        raise Conflict("This RFP is archived. Restore it before making changes.", code="rfp_archived")
