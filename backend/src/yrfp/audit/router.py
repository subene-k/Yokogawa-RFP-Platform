from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from yrfp.auth.deps import CurrentPrincipal, DbSession, require_permission
from yrfp.core.schemas import ApiModel, Page
from yrfp.models import AuditEvent, User

router = APIRouter(tags=["audit"], dependencies=[Depends(require_permission("view_audit"))])


class AuditEventOut(ApiModel):
    id: str
    created_at: datetime
    action: str
    entity_type: str
    entity_id: str | None
    actor_id: str | None
    actor_name: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    request_id: str | None


@router.get("/audit", response_model=Page[AuditEventOut])
def list_audit(
    principal: CurrentPrincipal,
    db: DbSession,
    entity_type: Annotated[str | None, Query(alias="entityType", max_length=64)] = None,
    entity_id: Annotated[str | None, Query(alias="entityId", max_length=64)] = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200, alias="pageSize")] = 50,
) -> Page[AuditEventOut]:
    stmt = (
        select(AuditEvent, User.display_name)
        .outerjoin(User, User.id == AuditEvent.actor_id)
        .where(AuditEvent.tenant_id == principal.tenant_id)
    )
    if entity_type:
        stmt = stmt.where(AuditEvent.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditEvent.entity_id == entity_id)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(AuditEvent.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    items = [
        AuditEventOut(
            id=str(e.id),
            created_at=e.created_at,
            action=e.action,
            entity_type=e.entity_type,
            entity_id=e.entity_id,
            actor_id=str(e.actor_id) if e.actor_id else None,
            actor_name=name,
            before=e.before,
            after=e.after,
            request_id=e.request_id,
        )
        for e, name in rows
    ]
    return Page[AuditEventOut](items=items, total=total, page=page, page_size=page_size)
