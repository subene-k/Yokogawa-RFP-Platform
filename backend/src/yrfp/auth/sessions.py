"""Server-side session lifecycle and principal loading."""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from yrfp.auth.principal import Principal, permissions_for
from yrfp.core.config import Settings
from yrfp.core.db import utcnow
from yrfp.core.security import new_session_token, sha256_hex
from yrfp.models import (
    AppRole,
    BusinessDomain,
    DomainMembership,
    Permission,
    RolePermission,
    User,
    UserSession,
)

# Avoid a write on every request: last_seen is refreshed at most this often.
_TOUCH_INTERVAL = timedelta(minutes=1)


def create_session(
    db: Session, user: User, settings: Settings, *, auth_method: str, ip_hash: str | None, user_agent: str | None
) -> str:
    token = new_session_token()
    now = utcnow()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=sha256_hex(token),
            auth_method=auth_method,
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(hours=settings.session_absolute_hours),
            ip_hash=ip_hash,
            user_agent=(user_agent or "")[:300] or None,
        )
    )
    user.last_login_at = now
    return token


def revoke_session(db: Session, token: str) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.token_hash == sha256_hex(token), UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def revoke_all_for_user(db: Session, user_id: uuid.UUID) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def load_session(db: Session, token: str, settings: Settings) -> tuple[UserSession, User] | None:
    """Return the live session and its active user, or None if missing/expired/revoked/idle."""
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == sha256_hex(token))
    ).first()
    if row is None:
        return None
    sess, user = row
    now = utcnow()
    idle_limit = timedelta(minutes=settings.session_idle_minutes)
    if sess.revoked_at is not None or sess.expires_at <= now or now - sess.last_seen_at > idle_limit:
        return None
    if not user.is_active:
        return None
    if now - sess.last_seen_at > _TOUCH_INTERVAL:
        sess.last_seen_at = now
        db.commit()
    return sess, user


def build_principal(db: Session, user: User, *, session_id: uuid.UUID | None = None) -> Principal:
    perm_rows = db.execute(
        select(Permission.key, RolePermission.enabled)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.app_role_id == user.app_role_id)
    ).all()
    domains = db.execute(
        select(BusinessDomain.id, BusinessDomain.code)
        .join(DomainMembership, DomainMembership.business_domain_id == BusinessDomain.id)
        .where(DomainMembership.user_id == user.id, BusinessDomain.is_active.is_(True))
    ).all()
    role_key = db.execute(select(AppRole.key).where(AppRole.id == user.app_role_id)).scalar_one()
    return Principal(
        user_id=user.id,
        tenant_id=user.tenant_id,
        email=user.email,
        display_name=user.display_name,
        role_key=role_key,
        permissions=permissions_for((k, e) for k, e in perm_rows),
        domain_ids=frozenset(d.id for d in domains),
        domain_codes=frozenset(d.code for d in domains),
        session_id=session_id,
    )
