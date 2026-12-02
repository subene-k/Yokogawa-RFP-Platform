"""Idempotent reference-data seed.

    python -m yrfp.seed                       # tenant, domains, roles, permission matrix, settings
    python -m yrfp.seed --admin-email a@b.c --admin-name "First Admin"

The first Admin is created only when ``--admin-email`` is given. In dev/test a local password is read from
the ``YRFP_SEED_ADMIN_PASSWORD`` environment variable (never hard-coded); in staging/prod the admin signs in
with SSO and no password is stored.
"""

from __future__ import annotations

import argparse
import os
import sys

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from yrfp.core.config import get_settings
from yrfp.core.db import session_factory
from yrfp.core.security import MIN_PASSWORD_LENGTH, hash_password
from yrfp.iam.catalog import (
    COMPLIANCE_VOCABULARIES,
    DOMAINS,
    PERMISSIONS,
    PROPOSAL_TYPES,
    ROLE_ADMIN,
    ROLES,
    TAG_VOCABULARY,
)
from yrfp.models import (
    AppRole,
    BusinessDomain,
    ComplianceVocabulary,
    DomainMembership,
    Permission,
    ProposalType,
    RolePermission,
    TagDimension,
    TagValue,
    Tenant,
    TenantSettings,
    User,
)


def seed_reference_data(db: Session, tenant_slug: str, tenant_name: str = "Yokogawa") -> Tenant:
    tenant = db.execute(select(Tenant).where(Tenant.slug == tenant_slug)).scalar_one_or_none()
    if tenant is None:
        tenant = Tenant(slug=tenant_slug, name=tenant_name)
        db.add(tenant)
        db.flush()
    if db.get(TenantSettings, tenant.id) is None:
        db.add(
            TenantSettings(
                tenant_id=tenant.id,
                brand_name="RFP Platform",
                responding_company="Yokogawa",
                invite_only=True,
                signup_domains=[],
                feature_flags={},
            )
        )

    for code, name, desc in DOMAINS:
        if (
            db.execute(
                select(BusinessDomain).where(BusinessDomain.tenant_id == tenant.id, BusinessDomain.code == code)
            ).scalar_one_or_none()
            is None
        ):
            db.add(BusinessDomain(tenant_id=tenant.id, code=code, name=name, description=desc))
    db.flush()

    domain_ids = {
        d.code: d.id for d in db.execute(select(BusinessDomain).where(BusinessDomain.tenant_id == tenant.id)).scalars()
    }
    for i, (code, name, domain_code, desc, ai_context) in enumerate(PROPOSAL_TYPES):
        exists = db.execute(
            select(ProposalType).where(ProposalType.tenant_id == tenant.id, ProposalType.code == code)
        ).scalar_one_or_none()
        if exists is not None:
            if exists.ai_context is None:  # rows created by migration 0004 get the default AI context
                exists.ai_context = ai_context
            continue
        if domain_code in domain_ids:
            db.add(
                ProposalType(
                    tenant_id=tenant.id,
                    business_domain_id=domain_ids[domain_code],
                    code=code,
                    name=name,
                    description=desc,
                    ai_context=ai_context,
                    sort_order=i,
                )
            )

    # Phase 5: tag vocabulary (only missing dimensions/values are added; admins' edits are kept).
    for i, (key, label, values) in enumerate(TAG_VOCABULARY):
        dim = db.execute(
            select(TagDimension).where(TagDimension.tenant_id == tenant.id, TagDimension.key == key)
        ).scalar_one_or_none()
        if dim is None:
            dim = TagDimension(tenant_id=tenant.id, key=key, label=label, sort_order=i)
            db.add(dim)
            db.flush()
        for j, (value, value_domain) in enumerate(values):
            domain_id = domain_ids.get(value_domain) if value_domain else None
            if value_domain and domain_id is None:
                continue
            if (
                db.execute(
                    select(TagValue).where(
                        TagValue.dimension_id == dim.id,
                        TagValue.value == value,
                        TagValue.business_domain_id.is_(None)
                        if domain_id is None
                        else TagValue.business_domain_id == domain_id,
                    )
                ).scalar_one_or_none()
                is None
            ):
                db.add(TagValue(dimension_id=dim.id, business_domain_id=domain_id, value=value, sort_order=j))

    # Phase 6: house compliance vocabularies (added once; admins' later edits are kept).
    for name, domain_code, desc, codes in COMPLIANCE_VOCABULARIES:
        vdomain = domain_ids.get(domain_code)
        if vdomain is None:
            continue
        exists_v = db.execute(
            select(ComplianceVocabulary).where(
                ComplianceVocabulary.tenant_id == tenant.id, ComplianceVocabulary.name == name
            )
        ).scalar_one_or_none()
        if exists_v is None:
            has_default = db.execute(
                select(ComplianceVocabulary.id).where(
                    ComplianceVocabulary.tenant_id == tenant.id,
                    ComplianceVocabulary.business_domain_id == vdomain,
                    ComplianceVocabulary.is_default.is_(True),
                    ComplianceVocabulary.is_active.is_(True),
                )
            ).first()
            db.add(
                ComplianceVocabulary(
                    tenant_id=tenant.id,
                    business_domain_id=vdomain,
                    name=name,
                    description=desc,
                    codes=[{"code": c, "label": lbl, "canonical": can} for c, lbl, can in codes],
                    is_default=has_default is None,
                    is_system=True,
                )
            )
            db.flush()

    roles: dict[str, AppRole] = {}
    for i, (key, label) in enumerate(ROLES):
        role = db.execute(
            select(AppRole).where(AppRole.tenant_id == tenant.id, AppRole.key == key)
        ).scalar_one_or_none()
        if role is None:
            role = AppRole(tenant_id=tenant.id, key=key, label=label, sort_order=i)
            db.add(role)
            db.flush()
        roles[key] = role

    for i, p in enumerate(PERMISSIONS):
        perm = db.execute(select(Permission).where(Permission.key == p.key)).scalar_one_or_none()
        if perm is None:
            perm = Permission(
                key=p.key, label=p.label, category=p.category, description=p.description or None, sort_order=i
            )
            db.add(perm)
            db.flush()
        for role_key, role in roles.items():
            # Only insert missing grants: never overwrite an Admin's later edits to the matrix.
            if db.get(RolePermission, (role.id, perm.id)) is None:
                db.add(RolePermission(app_role_id=role.id, permission_id=perm.id, enabled=role_key in p.defaults))
    db.flush()
    return tenant


def ensure_admin(db: Session, tenant: Tenant, email: str, name: str, password: str | None) -> User:
    email = email.strip().lower()
    user = db.execute(
        select(User).where(User.tenant_id == tenant.id, func.lower(User.email) == email)
    ).scalar_one_or_none()
    admin_role = db.execute(
        select(AppRole).where(AppRole.tenant_id == tenant.id, AppRole.key == ROLE_ADMIN)
    ).scalar_one()
    if user is None:
        user = User(
            tenant_id=tenant.id,
            email=email,
            display_name=name,
            app_role_id=admin_role.id,
            password_hash=hash_password(password) if password else None,
        )
        db.add(user)
        db.flush()
        for d in db.execute(select(BusinessDomain).where(BusinessDomain.tenant_id == tenant.id)).scalars():
            db.add(DomainMembership(user_id=user.id, business_domain_id=d.id))
    return user


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed Yokogawa RFP Platform reference data")
    parser.add_argument("--admin-email")
    parser.add_argument("--admin-name", default="Platform Admin")
    args = parser.parse_args(argv)
    settings = get_settings()

    password = None
    if args.admin_email and settings.local_login_enabled:
        password = os.environ.get("YRFP_SEED_ADMIN_PASSWORD")
        if not password or len(password) < MIN_PASSWORD_LENGTH:
            print(
                f"Set YRFP_SEED_ADMIN_PASSWORD (>= {MIN_PASSWORD_LENGTH} chars) to create a local admin.",
                file=sys.stderr,
            )
            return 2

    db = session_factory()()
    try:
        tenant = seed_reference_data(db, settings.default_tenant_slug)
        if args.admin_email:
            ensure_admin(db, tenant, args.admin_email, args.admin_name, password)
        db.commit()
    finally:
        db.close()
    print("Seed complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
