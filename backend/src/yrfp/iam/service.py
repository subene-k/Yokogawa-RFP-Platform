"""User, role and permission management (business rules live here, not in the router)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from yrfp.audit import service as audit
from yrfp.auth.principal import Principal
from yrfp.auth.sessions import revoke_all_for_user
from yrfp.core.config import Settings
from yrfp.core.errors import AppError, Conflict, NotFound, PreconditionFailed
from yrfp.core.security import MIN_PASSWORD_LENGTH, hash_password
from yrfp.iam.catalog import ADMIN_LOCKED_PERMISSIONS, PERMISSIONS, ROLE_ADMIN
from yrfp.iam.schemas import (
    DomainRef,
    PermissionMatrix,
    PermissionRow,
    RoleOut,
    UserCreate,
    UserOut,
    UserUpdate,
)
from yrfp.models import AppRole, BusinessDomain, DomainMembership, Permission, RolePermission, User

_YOKOGAWA_KEYS = {p.key for p in PERMISSIONS if p.yokogawa}


def _role_by_key(db: Session, tenant_id: uuid.UUID, key: str) -> AppRole:
    role = db.execute(select(AppRole).where(AppRole.tenant_id == tenant_id, AppRole.key == key)).scalar_one_or_none()
    if role is None:
        raise AppError(f"Unknown role '{key}'.", code="unknown_role")
    return role


def _domains_by_codes(db: Session, tenant_id: uuid.UUID, codes: Sequence[str]) -> list[BusinessDomain]:
    wanted = {c.strip().upper() for c in codes if c.strip()}
    if not wanted:
        return []
    found = (
        db.execute(select(BusinessDomain).where(BusinessDomain.tenant_id == tenant_id, BusinessDomain.code.in_(wanted)))
        .scalars()
        .all()
    )
    missing = wanted - {d.code for d in found}
    if missing:
        raise AppError(f"Unknown business domain(s): {', '.join(sorted(missing))}.", code="unknown_domain")
    return list(found)


def _user_domains(db: Session, user_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[DomainRef]]:
    out: dict[uuid.UUID, list[DomainRef]] = {uid: [] for uid in user_ids}
    if not user_ids:
        return out
    rows = db.execute(
        select(DomainMembership.user_id, BusinessDomain)
        .join(BusinessDomain, BusinessDomain.id == DomainMembership.business_domain_id)
        .where(DomainMembership.user_id.in_(list(user_ids)))
        .order_by(BusinessDomain.code)
    ).all()
    for uid, d in rows:
        out[uid].append(DomainRef(id=str(d.id), code=d.code, name=d.name))
    return out


def to_out(user: User, domains: list[DomainRef]) -> UserOut:
    return UserOut(
        id=str(user.id),
        email=user.email,
        display_name=user.display_name,
        role=user.role.key,
        role_label=user.role.label,
        is_active=user.is_active,
        domains=domains,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        version=user.version,
    )


def _snapshot(user: User, domains: list[str] | None = None) -> dict[str, object]:
    snap: dict[str, object] = {
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role.key if user.role else None,
        "is_active": user.is_active,
    }
    if domains is not None:
        snap["domains"] = sorted(domains)
    return snap


def list_users(
    db: Session, principal: Principal, *, q: str | None, page: int, page_size: int
) -> tuple[list[UserOut], int]:
    stmt = select(User).where(User.tenant_id == principal.tenant_id)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.email).like(like), func.lower(User.display_name).like(like)))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    users = (
        db.execute(stmt.order_by(func.lower(User.display_name)).offset((page - 1) * page_size).limit(page_size))
        .scalars()
        .all()
    )
    doms = _user_domains(db, [u.id for u in users])
    return [to_out(u, doms[u.id]) for u in users], total


def get_user(db: Session, principal: Principal, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None or user.tenant_id != principal.tenant_id:
        raise NotFound()
    return user


def user_out(db: Session, user: User) -> UserOut:
    return to_out(user, _user_domains(db, [user.id])[user.id])


def create_user(db: Session, principal: Principal, body: UserCreate, settings: Settings) -> UserOut:
    email = body.email.strip().lower()
    exists = db.execute(
        select(User.id).where(User.tenant_id == principal.tenant_id, func.lower(User.email) == email)
    ).first()
    if exists:
        raise Conflict("A user with this email already exists.", code="email_taken")
    role = _role_by_key(db, principal.tenant_id, body.role)
    domains = _domains_by_codes(db, principal.tenant_id, body.domain_codes)

    password_hash = None
    if body.password:
        if not settings.local_login_enabled:
            raise AppError("Passwords are not used when single sign-on is enforced.", code="local_login_disabled")
        if len(body.password) < MIN_PASSWORD_LENGTH:
            raise AppError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.", code="weak_password")
        password_hash = hash_password(body.password)

    user = User(
        tenant_id=principal.tenant_id,
        email=email,
        display_name=body.display_name,
        app_role_id=role.id,
        password_hash=password_hash,
        created_by=principal.user_id,
        updated_by=principal.user_id,
    )
    user.role = role
    db.add(user)
    db.flush()
    for d in domains:
        db.add(DomainMembership(user_id=user.id, business_domain_id=d.id))
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="user.create",
        entity_type="user",
        entity_id=user.id,
        after=_snapshot(user, [d.code for d in domains]),
    )
    db.commit()
    return user_out(db, user)


def _active_admin_count(db: Session, tenant_id: uuid.UUID) -> int:
    return db.execute(
        select(func.count(User.id))
        .join(AppRole, AppRole.id == User.app_role_id)
        .where(User.tenant_id == tenant_id, User.is_active.is_(True), AppRole.key == ROLE_ADMIN)
    ).scalar_one()


def update_user(
    db: Session, principal: Principal, user_id: uuid.UUID, body: UserUpdate, expected_version: int | None
) -> UserOut:
    user = get_user(db, principal, user_id)
    if expected_version is not None and expected_version != user.version:
        raise PreconditionFailed()
    before = _snapshot(user)

    is_self = user.id == principal.user_id
    losing_admin = False
    if body.role is not None and body.role != user.role.key:
        if is_self:
            raise AppError("You cannot change your own role.", code="self_role_change")
        new_role = _role_by_key(db, principal.tenant_id, body.role)
        losing_admin = user.role.key == ROLE_ADMIN and new_role.key != ROLE_ADMIN
        user.app_role_id = new_role.id
        user.role = new_role
    if body.is_active is not None and body.is_active != user.is_active:
        if is_self and not body.is_active:
            raise AppError("You cannot deactivate your own account.", code="self_deactivate")
        if not body.is_active and user.role.key == ROLE_ADMIN:
            losing_admin = True
        user.is_active = body.is_active
    if (
        losing_admin
        and before["is_active"]
        and before["role"] == ROLE_ADMIN
        and _active_admin_count(db, principal.tenant_id) <= 1
    ):
        db.rollback()
        raise Conflict("At least one active Admin must remain.", code="last_admin")
    if body.display_name is not None:
        user.display_name = body.display_name.strip()

    after = _snapshot(user)
    if after != before:
        user.version += 1
        user.updated_by = principal.user_id
        if not user.is_active:
            revoke_all_for_user(db, user.id)
        audit.record(
            db,
            tenant_id=principal.tenant_id,
            actor=principal,
            action="user.update",
            entity_type="user",
            entity_id=user.id,
            before=before,
            after=after,
        )
    db.commit()
    return user_out(db, user)


def set_user_domains(db: Session, principal: Principal, user_id: uuid.UUID, codes: Sequence[str]) -> UserOut:
    user = get_user(db, principal, user_id)
    current = {d.code for d in _user_domains(db, [user.id])[user.id]}
    domains = _domains_by_codes(db, principal.tenant_id, codes)
    target = {d.code for d in domains}
    if current != target:
        db.query(DomainMembership).filter(DomainMembership.user_id == user.id).delete()
        for d in domains:
            db.add(DomainMembership(user_id=user.id, business_domain_id=d.id))
        user.version += 1
        user.updated_by = principal.user_id
        audit.record(
            db,
            tenant_id=principal.tenant_id,
            actor=principal,
            action="user.domains_update",
            entity_type="user",
            entity_id=user.id,
            before={"domains": sorted(current)},
            after={"domains": sorted(target)},
        )
    db.commit()
    return user_out(db, user)


def list_roles(db: Session, tenant_id: uuid.UUID) -> list[RoleOut]:
    roles = db.execute(select(AppRole).where(AppRole.tenant_id == tenant_id).order_by(AppRole.sort_order)).scalars()
    return [RoleOut(key=r.key, label=r.label) for r in roles]


def permission_matrix(db: Session, tenant_id: uuid.UUID) -> PermissionMatrix:
    roles = (
        db.execute(select(AppRole).where(AppRole.tenant_id == tenant_id).order_by(AppRole.sort_order)).scalars().all()
    )
    perms = db.execute(select(Permission).order_by(Permission.sort_order)).scalars().all()
    grants = (
        db.execute(select(RolePermission).where(RolePermission.app_role_id.in_([r.id for r in roles]))).scalars().all()
    )
    enabled = {(g.app_role_id, g.permission_id): g.enabled for g in grants}
    return PermissionMatrix(
        roles=[RoleOut(key=r.key, label=r.label) for r in roles],
        permissions=[
            PermissionRow(
                key=p.key,
                label=p.label,
                category=p.category,
                description=p.description,
                yokogawa=p.key in _YOKOGAWA_KEYS,
                roles={r.key: enabled.get((r.id, p.id), False) for r in roles},
                locked_roles=[ROLE_ADMIN] if p.key in ADMIN_LOCKED_PERMISSIONS else [],
            )
            for p in perms
        ],
    )


def set_permission(
    db: Session, principal: Principal, role_key: str, permission_key: str, enabled: bool
) -> PermissionMatrix:
    role = _role_by_key(db, principal.tenant_id, role_key)
    perm = db.execute(select(Permission).where(Permission.key == permission_key)).scalar_one_or_none()
    if perm is None:
        raise AppError(f"Unknown permission '{permission_key}'.", code="unknown_permission")
    if role.key == ROLE_ADMIN and perm.key in ADMIN_LOCKED_PERMISSIONS and not enabled:
        raise Conflict(
            "This permission cannot be removed from Admin (it would lock everyone out).", code="locked_permission"
        )
    grant = db.get(RolePermission, (role.id, perm.id))
    before = grant.enabled if grant else False
    if grant is None:
        grant = RolePermission(app_role_id=role.id, permission_id=perm.id, enabled=enabled)
        db.add(grant)
    else:
        grant.enabled = enabled
    if before != enabled:
        audit.record(
            db,
            tenant_id=principal.tenant_id,
            actor=principal,
            action="permission.update",
            entity_type="role_permission",
            entity_id=f"{role.key}:{perm.key}",
            before={"enabled": before},
            after={"enabled": enabled},
        )
    db.commit()
    return permission_matrix(db, principal.tenant_id)
