"""The authenticated caller and the authorisation checks every route must use."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import ColumnElement, false
from sqlalchemy.orm import InstrumentedAttribute

from yrfp.core.errors import Forbidden, NotFound


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    email: str
    display_name: str
    role_key: str
    permissions: frozenset[str]
    domain_ids: frozenset[uuid.UUID]
    session_id: uuid.UUID | None = None
    request_id: str | None = None
    ip_hash: str | None = None
    domain_codes: frozenset[str] = field(default_factory=frozenset)

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    def require(self, *permissions: str) -> None:
        """Raise Forbidden unless the caller holds every listed permission."""
        missing = [p for p in permissions if p not in self.permissions]
        if missing:
            raise Forbidden(code="permission_denied", extra={"missing": missing})

    def has_domain(self, domain_id: uuid.UUID | None) -> bool:
        return domain_id is not None and domain_id in self.domain_ids

    def require_domain(self, domain_id: uuid.UUID | None) -> None:
        """Resources in other business domains are reported as not found (no existence leak)."""
        if not self.has_domain(domain_id):
            raise NotFound()

    def domain_filter(self, column: InstrumentedAttribute[uuid.UUID] | ColumnElement[uuid.UUID]) -> ColumnElement[bool]:
        """SQL predicate restricting a domain-scoped query to the caller's domains.

        Every list/search query over a domain-scoped table MUST include this predicate in SQL.
        """
        if not self.domain_ids:
            return false()
        return column.in_(list(self.domain_ids))


def permissions_for(rows: Iterable[tuple[str, bool]]) -> frozenset[str]:
    return frozenset(key for key, enabled in rows if enabled)
