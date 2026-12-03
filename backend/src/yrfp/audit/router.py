"""Audit viewer (Admin, ``view_audit``): filter by action, entity, actor, domain and time; CSV export.

The log itself is append-only (database trigger); this API only reads it.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from yrfp.auth.deps import CurrentPrincipal, DbSession, require_permission
from yrfp.auth.principal import Principal
from yrfp.collab.schemas import AuditEventOut
from yrfp.core.errors import AppError
from yrfp.core.schemas import Page
from yrfp.models import AuditEvent, BusinessDomain, User

router = APIRouter(tags=["audit"], dependencies=[Depends(require_permission("view_audit"))])

CSV_LIMIT = 50_000
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _filtered(
    db: Session,
    principal: Principal,
    *,
    entity_type: str | None,
    entity_id: str | None,
    action: str | None,
    actor: str | None,
    domain: str | None,
    date_from: date | None,
    date_to: date | None,
) -> Any:
    stmt = (
        select(AuditEvent, User.display_name, BusinessDomain.code)
        .outerjoin(User, User.id == AuditEvent.actor_id)
        .outerjoin(BusinessDomain, BusinessDomain.id == AuditEvent.business_domain_id)
        .where(AuditEvent.tenant_id == principal.tenant_id)
    )
    if entity_type:
        stmt = stmt.where(AuditEvent.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditEvent.entity_id == entity_id)
    if action:
        # "section." matches every section action; a full name matches exactly.
        a = action.replace("%", "").replace("_", r"\_")
        stmt = stmt.where(
            AuditEvent.action.like(f"{a}%", escape="\\") if action.endswith(".") else AuditEvent.action == action
        )
    if actor:
        try:
            stmt = stmt.where(AuditEvent.actor_id == uuid.UUID(actor))
        except ValueError as exc:
            raise AppError("Invalid actor.", code="invalid_id") from exc
    if domain:
        stmt = stmt.where(BusinessDomain.code == domain)
    if date_from:
        stmt = stmt.where(AuditEvent.created_at >= datetime.combine(date_from, time.min, tzinfo=UTC))
    if date_to:
        stmt = stmt.where(AuditEvent.created_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=UTC))
    return stmt


def _out(e: AuditEvent, name: str | None, code: str | None) -> AuditEventOut:
    return AuditEventOut(
        id=str(e.id),
        created_at=e.created_at,
        action=e.action,
        entity_type=e.entity_type,
        entity_id=e.entity_id,
        actor_id=str(e.actor_id) if e.actor_id else None,
        actor_name=name,
        domain_code=code,
        before=e.before,
        after=e.after,
        request_id=e.request_id,
    )


Filters = Annotated[str | None, Query(max_length=64)]


@router.get("/audit", response_model=Page[AuditEventOut])
def list_audit(
    principal: CurrentPrincipal,
    db: DbSession,
    entity_type: Annotated[str | None, Query(alias="entityType", max_length=64)] = None,
    entity_id: Annotated[str | None, Query(alias="entityId", max_length=64)] = None,
    action: Filters = None,
    actor: Filters = None,
    domain: Annotated[str | None, Query(max_length=16)] = None,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200, alias="pageSize")] = 50,
) -> Page[AuditEventOut]:
    stmt = _filtered(
        db,
        principal,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor=actor,
        domain=domain,
        date_from=date_from,
        date_to=date_to,
    )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(AuditEvent.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return Page[AuditEventOut](items=[_out(e, n, c) for e, n, c in rows], total=total, page=page, page_size=page_size)


@router.get("/audit/actions", response_model=list[str])
def audit_actions(principal: CurrentPrincipal, db: DbSession) -> list[str]:
    """Distinct action names (for the viewer's filter list)."""
    return list(
        db.execute(
            select(AuditEvent.action)
            .where(AuditEvent.tenant_id == principal.tenant_id)
            .distinct()
            .order_by(AuditEvent.action)
        ).scalars()
    )


def _cell(v: object) -> object:
    return "'" + v if isinstance(v, str) and v.startswith(_FORMULA_START) else v


@router.get("/audit/export.csv")
def export_audit(
    principal: CurrentPrincipal,
    db: DbSession,
    entity_type: Annotated[str | None, Query(alias="entityType", max_length=64)] = None,
    action: Filters = None,
    actor: Filters = None,
    domain: Annotated[str | None, Query(max_length=16)] = None,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
) -> Response:
    import json

    stmt = _filtered(
        db,
        principal,
        entity_type=entity_type,
        entity_id=None,
        action=action,
        actor=actor,
        domain=domain,
        date_from=date_from,
        date_to=date_to,
    )
    rows = db.execute(stmt.order_by(AuditEvent.created_at.desc()).limit(CSV_LIMIT)).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["time (UTC)", "action", "entity type", "entity id", "actor", "domain", "before", "after", "request id"])
    for e, name, code in rows:
        w.writerow(
            [
                _cell(x)
                for x in (
                    e.created_at.isoformat(),
                    e.action,
                    e.entity_type,
                    e.entity_id or "",
                    name or "",
                    code or "",
                    json.dumps(e.before, ensure_ascii=False) if e.before else "",
                    json.dumps(e.after, ensure_ascii=False) if e.after else "",
                    e.request_id or "",
                )
            ]
        )
    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=audit-log.csv", "X-Content-Type-Options": "nosniff"},
    )
