"""Business domains (RSBM / DES).

Users see only the domains they are members of. Users with ``manage_users`` see all domains so they can
assign memberships.
"""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from yrfp.auth.deps import CurrentPrincipal, DbSession
from yrfp.core.schemas import ApiModel
from yrfp.models import BusinessDomain

router = APIRouter(tags=["domains"])


class BusinessDomainOut(ApiModel):
    id: str
    code: str
    name: str
    description: str | None
    is_member: bool


@router.get("/domains", response_model=list[BusinessDomainOut])
def list_domains(principal: CurrentPrincipal, db: DbSession) -> list[BusinessDomainOut]:
    stmt = select(BusinessDomain).where(
        BusinessDomain.tenant_id == principal.tenant_id, BusinessDomain.is_active.is_(True)
    )
    if not principal.can("manage_users"):
        stmt = stmt.where(principal.domain_filter(BusinessDomain.id))
    rows = db.execute(stmt.order_by(BusinessDomain.code)).scalars().all()
    return [
        BusinessDomainOut(
            id=str(d.id), code=d.code, name=d.name, description=d.description, is_member=principal.has_domain(d.id)
        )
        for d in rows
    ]
