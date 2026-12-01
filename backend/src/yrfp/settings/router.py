"""Tenant settings (Emplay: RFP Settings > Tenant Settings)."""

from __future__ import annotations

import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header
from pydantic import EmailStr, Field, field_validator

from yrfp.audit import service as audit
from yrfp.auth.deps import CurrentPrincipal, DbSession, require_permission
from yrfp.core.errors import NotFound, PreconditionFailed
from yrfp.core.schemas import ApiModel
from yrfp.models import TenantSettings

router = APIRouter(prefix="/settings", tags=["settings"])

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_DOMAIN = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+$")

# Feature flags that can be toggled. Everything defaults to off; modules land in later phases.
KNOWN_FLAGS = ("tenderDiscovery", "dealReview", "anomalyCheck")


class TenantSettingsOut(ApiModel):
    brand_name: str
    responding_company: str
    accent_color: str
    sidebar_color: str
    sender_name: str | None
    sender_address: str | None
    support_email: str | None
    signup_domains: list[str]
    invite_only: bool
    notifications_enabled: bool
    feature_flags: dict[str, Any]
    version: int


class TenantSettingsUpdate(ApiModel):
    brand_name: str | None = Field(default=None, min_length=1, max_length=100)
    responding_company: str | None = Field(default=None, max_length=200)
    accent_color: str | None = None
    sidebar_color: str | None = None
    sender_name: str | None = Field(default=None, max_length=200)
    sender_address: EmailStr | None = None
    support_email: EmailStr | None = None
    signup_domains: list[str] | None = None
    invite_only: bool | None = None
    notifications_enabled: bool | None = None
    feature_flags: dict[str, bool] | None = None

    @field_validator("accent_color", "sidebar_color")
    @classmethod
    def _hex(cls, v: str | None) -> str | None:
        if v is not None and not _HEX.match(v):
            raise ValueError("Colour must be a 6-digit hex value such as #003F5C")
        return v.upper() if v else v

    @field_validator("signup_domains")
    @classmethod
    def _domains(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        cleaned = sorted({d.strip().lower() for d in v if d.strip()})
        bad = [d for d in cleaned if not _DOMAIN.match(d)]
        if bad:
            raise ValueError(f"Invalid domain(s): {', '.join(bad)}")
        return cleaned

    @field_validator("feature_flags")
    @classmethod
    def _flags(cls, v: dict[str, bool] | None) -> dict[str, bool] | None:
        if v is None:
            return v
        unknown = set(v) - set(KNOWN_FLAGS)
        if unknown:
            raise ValueError(f"Unknown feature flag(s): {', '.join(sorted(unknown))}")
        return v


def _out(ts: TenantSettings) -> TenantSettingsOut:
    return TenantSettingsOut.model_validate(ts)


def _load(db: DbSession, principal: CurrentPrincipal) -> TenantSettings:
    ts = db.get(TenantSettings, principal.tenant_id)
    if ts is None:
        raise NotFound()
    return ts


@router.get("/tenant", response_model=TenantSettingsOut)
def get_tenant_settings(principal: CurrentPrincipal, db: DbSession) -> TenantSettingsOut:
    return _out(_load(db, principal))


@router.patch(
    "/tenant", response_model=TenantSettingsOut, dependencies=[Depends(require_permission("manage_settings"))]
)
def update_tenant_settings(
    body: TenantSettingsUpdate,
    principal: CurrentPrincipal,
    db: DbSession,
    if_match: Annotated[str | None, Header()] = None,
) -> TenantSettingsOut:
    ts = _load(db, principal)
    if if_match is not None and if_match.strip().strip('"') != str(ts.version):
        raise PreconditionFailed()
    before = _out(ts).model_dump()
    changes = body.model_dump(exclude_unset=True)
    if "feature_flags" in changes and changes["feature_flags"] is not None:
        changes["feature_flags"] = {**ts.feature_flags, **changes["feature_flags"]}
    for field, value in changes.items():
        if field in ("brand_name",) and value is None:
            continue
        setattr(ts, field, value)
    after = _out(ts).model_dump()
    if after != before:
        ts.version += 1
        ts.updated_by = principal.user_id
        diff_before = {k: before[k] for k in changes if before.get(k) != after.get(k)}
        diff_after = {k: after[k] for k in diff_before}
        audit.record(
            db,
            tenant_id=principal.tenant_id,
            actor=principal,
            action="tenant_settings.update",
            entity_type="tenant_settings",
            entity_id=principal.tenant_id,
            before=diff_before,
            after=diff_after,
        )
    db.commit()
    return _out(ts)
