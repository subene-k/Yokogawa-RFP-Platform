"""Audit trail helper. Call within the same transaction as the change being audited."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from yrfp.auth.principal import Principal
from yrfp.models import AuditEvent

# Keys never written to the audit log even if present in a before/after snapshot.
_REDACT_KEYS = {"password", "password_hash", "token", "token_hash", "secret", "client_secret"}


def _clean(data: dict[str, Any] | None) -> dict[str, Any] | None:
    if data is None:
        return None
    return {k: ("[redacted]" if k in _REDACT_KEYS else v) for k, v in data.items()}


def record(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    action: str,
    entity_type: str,
    entity_id: str | uuid.UUID | None = None,
    actor: Principal | None = None,
    actor_id: uuid.UUID | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    business_domain_id: uuid.UUID | None = None,
    request_id: str | None = None,
    ip_hash: str | None = None,
) -> AuditEvent:
    event = AuditEvent(
        tenant_id=tenant_id,
        actor_id=actor.user_id if actor else actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        business_domain_id=business_domain_id,
        before=_clean(before),
        after=_clean(after),
        request_id=request_id or (actor.request_id if actor else None),
        ip_hash=ip_hash or (actor.ip_hash if actor else None),
    )
    db.add(event)
    return event
