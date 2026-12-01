"""Authentication endpoints.

* Local email/password login exists for dev/test only (``YRFP_LOCAL_LOGIN_ENABLED``); configuration
  validation refuses it in staging/prod.
* OIDC (authorisation code + PKCE) is the production sign-in. Only pre-provisioned, active users may sign
  in (no self-registration) until Yokogawa decides on JIT/SCIM provisioning (OPEN_QUESTIONS Q-02).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import EmailStr, Field
from sqlalchemy import func, select

from yrfp.audit import service as audit
from yrfp.auth.deps import AppSettings, CurrentPrincipal, DbSession, client_ip_hash
from yrfp.auth.oidc import OidcClient, OidcError, get_oidc_client
from yrfp.auth.ratelimit import LoginRateLimiter
from yrfp.auth.sessions import create_session, revoke_session
from yrfp.core.config import Settings
from yrfp.core.errors import AppError, Forbidden, TooManyRequests, Unauthenticated
from yrfp.core.schemas import ApiModel
from yrfp.core.security import verify_password
from yrfp.models import BusinessDomain, Tenant, TenantSettings, User

router = APIRouter(prefix="/auth", tags=["auth"])

_limiter: LoginRateLimiter | None = None


def get_limiter(settings: Settings) -> LoginRateLimiter:
    global _limiter
    if _limiter is None:
        _limiter = LoginRateLimiter(settings.login_rate_limit_attempts, settings.login_rate_limit_window_seconds)
    return _limiter


_INVALID = "Invalid email or password."


class LoginRequest(ApiModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class AuthConfig(ApiModel):
    local_login_enabled: bool
    oidc_enabled: bool
    brand_name: str


class MeDomain(ApiModel):
    id: str
    code: str
    name: str


class MeOut(ApiModel):
    id: str
    email: str
    display_name: str
    role: str
    permissions: list[str]
    domains: list[MeDomain]
    brand_name: str
    responding_company: str
    accent_color: str
    sidebar_color: str
    feature_flags: dict[str, Any]


def _set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_absolute_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _tenant_settings(db: DbSession, settings: Settings) -> TenantSettings | None:
    return db.execute(
        select(TenantSettings)
        .join(Tenant, Tenant.id == TenantSettings.tenant_id)
        .where(Tenant.slug == settings.default_tenant_slug)
    ).scalar_one_or_none()


@router.get("/config", response_model=AuthConfig)
def auth_config(db: DbSession, settings: AppSettings) -> AuthConfig:
    """Public: tells the login page which sign-in methods are available."""
    ts = _tenant_settings(db, settings)
    return AuthConfig(
        local_login_enabled=settings.local_login_enabled,
        oidc_enabled=settings.oidc_enabled,
        brand_name=ts.brand_name if ts else settings.app_name,
    )


@router.post("/login", status_code=204)
def login(body: LoginRequest, request: Request, response: Response, db: DbSession, settings: AppSettings) -> None:
    if not settings.local_login_enabled:
        raise Forbidden("Password sign-in is disabled. Use single sign-on.", code="local_login_disabled")
    ip_hash = client_ip_hash(request, settings) or "unknown"
    email = body.email.strip().lower()
    key = f"{ip_hash}:{email}"
    limiter = get_limiter(settings)
    if limiter.is_blocked(key):
        raise TooManyRequests()

    tenant = db.execute(select(Tenant).where(Tenant.slug == settings.default_tenant_slug)).scalar_one_or_none()
    user = None
    if tenant is not None:
        user = db.execute(
            select(User).where(User.tenant_id == tenant.id, func.lower(User.email) == email)
        ).scalar_one_or_none()
    # verify_password runs even when the user is missing, keeping response time uniform.
    ok = verify_password(user.password_hash if user else None, body.password)
    if not ok or user is None or not user.is_active:
        limiter.hit(key)
        if tenant is not None:
            audit.record(
                db,
                tenant_id=tenant.id,
                action="auth.login_failed",
                entity_type="user",
                entity_id=user.id if user else None,
                ip_hash=ip_hash,
                request_id=getattr(request.state, "request_id", None),
            )
            db.commit()
        raise Unauthenticated(_INVALID, code="invalid_credentials")

    limiter.reset(key)
    token = create_session(
        db, user, settings, auth_method="local", ip_hash=ip_hash, user_agent=request.headers.get("user-agent")
    )
    audit.record(
        db,
        tenant_id=user.tenant_id,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        actor_id=user.id,
        after={"method": "local"},
        ip_hash=ip_hash,
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    _set_session_cookie(response, token, settings)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: DbSession, settings: AppSettings) -> None:
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        revoke_session(db, token)
        db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")


@router.get("/me", response_model=MeOut)
def me(principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> MeOut:
    ts = db.get(TenantSettings, principal.tenant_id)
    domains = (
        db.execute(
            select(BusinessDomain)
            .where(BusinessDomain.id.in_(list(principal.domain_ids)))
            .order_by(BusinessDomain.code)
        )
        .scalars()
        .all()
        if principal.domain_ids
        else []
    )
    return MeOut(
        id=str(principal.user_id),
        email=principal.email,
        display_name=principal.display_name,
        role=principal.role_key,
        permissions=sorted(principal.permissions),
        domains=[MeDomain(id=str(d.id), code=d.code, name=d.name) for d in domains],
        brand_name=ts.brand_name if ts else settings.app_name,
        responding_company=ts.responding_company if ts else "",
        accent_color=ts.accent_color if ts else "#00BCEB",
        sidebar_color=ts.sidebar_color if ts else "#003F5C",
        feature_flags=ts.feature_flags if ts else {},
    )


# ---------------------------------------------------------------- OIDC


@router.get("/oidc/login")
def oidc_login(request: Request, settings: AppSettings) -> RedirectResponse:
    client = _require_oidc(settings)
    url, state_cookie = client.authorization_redirect()
    redirect = RedirectResponse(url, status_code=302)
    redirect.set_cookie(
        OidcClient.STATE_COOKIE,
        state_cookie,
        max_age=600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api/v1/auth/oidc",
    )
    return redirect


@router.get("/oidc/callback")
def oidc_callback(
    request: Request, db: DbSession, settings: AppSettings, code: str | None = None, state: str | None = None
) -> RedirectResponse:
    client = _require_oidc(settings)
    failure = RedirectResponse(f"{settings.public_base_url}/login?error=sso_failed", status_code=302)
    failure.delete_cookie(OidcClient.STATE_COOKIE, path="/api/v1/auth/oidc")
    state_cookie = request.cookies.get(OidcClient.STATE_COOKIE)
    if not code or not state or not state_cookie:
        return failure
    try:
        claims = client.complete(code=code, state=state, state_cookie=state_cookie)
    except OidcError:
        return failure

    email = str(claims.get("email") or "").strip().lower()
    subject = str(claims.get("sub") or "")
    tenant = db.execute(select(Tenant).where(Tenant.slug == settings.default_tenant_slug)).scalar_one_or_none()
    if tenant is None or not subject:
        return failure
    user = db.execute(select(User).where(User.tenant_id == tenant.id, User.idp_subject == subject)).scalar_one_or_none()
    if user is None and email:
        user = db.execute(
            select(User).where(User.tenant_id == tenant.id, func.lower(User.email) == email, User.idp_subject.is_(None))
        ).scalar_one_or_none()
        if user is not None:
            user.idp_subject = subject  # link on first SSO login
    if user is None or not user.is_active:
        audit.record(
            db,
            tenant_id=tenant.id,
            action="auth.sso_rejected",
            entity_type="user",
            entity_id=user.id if user else None,
            ip_hash=client_ip_hash(request, settings),
        )
        db.commit()
        return RedirectResponse(f"{settings.public_base_url}/login?error=not_provisioned", status_code=302)

    token = create_session(
        db,
        user,
        settings,
        auth_method="oidc",
        ip_hash=client_ip_hash(request, settings),
        user_agent=request.headers.get("user-agent"),
    )
    audit.record(
        db,
        tenant_id=user.tenant_id,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        actor_id=user.id,
        after={"method": "oidc"},
        ip_hash=client_ip_hash(request, settings),
    )
    db.commit()
    ok = RedirectResponse(f"{settings.public_base_url}/", status_code=302)
    ok.delete_cookie(OidcClient.STATE_COOKIE, path="/api/v1/auth/oidc")
    _set_session_cookie(ok, token, settings)
    return ok


def _require_oidc(settings: Settings) -> OidcClient:
    client = get_oidc_client(settings)
    if client is None:
        raise AppError("Single sign-on is not configured.", code="oidc_not_configured")
    return client
