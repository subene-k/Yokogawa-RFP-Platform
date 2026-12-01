"""FastAPI dependencies for authentication and authorisation.

Usage in routers::

    @router.get("/users", dependencies=[Depends(require_permission("manage_users"))])
    def list_users(principal: CurrentPrincipal, db: DbSession): ...

Every business route must depend on ``CurrentPrincipal`` (directly or via ``require_permission``).
``tests/test_route_security.py`` fails the build if a route under /api/v1 is reachable without it.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from yrfp.auth.principal import Principal
from yrfp.auth.sessions import build_principal, load_session
from yrfp.core.config import Settings, get_settings
from yrfp.core.db import get_db
from yrfp.core.errors import Unauthenticated
from yrfp.core.security import keyed_hash

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def client_ip_hash(request: Request, settings: Settings) -> str | None:
    host = request.client.host if request.client else None
    return keyed_hash(settings.secret_key.get_secret_value(), host) if host else None


def get_current_principal(request: Request, db: DbSession, settings: AppSettings) -> Principal:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise Unauthenticated()
    loaded = load_session(db, token, settings)
    if loaded is None:
        raise Unauthenticated(code="session_expired", detail="Your session has expired. Please sign in again.")
    sess, user = loaded
    principal = build_principal(db, user, session_id=sess.id)
    principal = dataclasses.replace(
        principal,
        request_id=getattr(request.state, "request_id", None),
        ip_hash=client_ip_hash(request, settings),
    )
    request.state.principal = principal
    return principal


CurrentPrincipal = Annotated[Principal, Depends(get_current_principal)]


def require_permission(*permissions: str) -> Callable[[Principal], Principal]:
    def _dep(principal: CurrentPrincipal) -> Principal:
        principal.require(*permissions)
        return principal

    _dep.__name__ = f"require_{'_'.join(permissions)}"
    return _dep
