from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tests.conftest import PASSWORD, Seeded, login
from yrfp.core.config import get_settings
from yrfp.core.db import utcnow
from yrfp.models import AuditEvent, User, UserSession


def test_auth_config_is_public(client: TestClient, seeded: Seeded) -> None:
    r = client.get("/api/v1/auth/config")
    assert r.status_code == 200
    assert r.json() == {"localLoginEnabled": True, "oidcEnabled": False, "brandName": "RFP Platform"}


def test_login_sets_httponly_session_cookie_and_me_returns_principal(client: TestClient, seeded: Seeded) -> None:
    r = client.post("/api/v1/auth/login", json={"email": "ADMIN@example.com", "password": PASSWORD})
    assert r.status_code == 204
    set_cookie = r.headers["set-cookie"].lower()
    assert "yrfp_session=" in set_cookie and "httponly" in set_cookie and "samesite=lax" in set_cookie

    me = client.get("/api/v1/auth/me").json()
    assert me["email"] == "admin@example.com"
    assert me["role"] == "admin"
    assert {d["code"] for d in me["domains"]} == {"RSBM", "DES"}
    assert "manage_users" in me["permissions"]
    assert me["respondingCompany"] == "Yokogawa"


def test_session_token_is_stored_hashed(client: TestClient, seeded: Seeded, db: Session) -> None:
    login(client, seeded.admin.email)
    token = client.cookies.get("yrfp_session")
    assert token
    hashes = db.execute(select(UserSession.token_hash)).scalars().all()
    assert token not in hashes and len(hashes) == 1 and len(hashes[0]) == 64


def test_wrong_password_and_unknown_user_give_same_generic_error(client: TestClient, seeded: Seeded) -> None:
    a = client.post("/api/v1/auth/login", json={"email": seeded.admin.email, "password": "wrong-password"})
    b = client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrong-password"})
    assert a.status_code == b.status_code == 401
    assert a.json()["detail"] == b.json()["detail"] == "Invalid email or password."
    assert a.headers["content-type"].startswith("application/problem+json")


def test_inactive_user_cannot_log_in(client: TestClient, seeded: Seeded, db: Session) -> None:
    db.execute(update(User).where(User.id == seeded.member.id).values(is_active=False))
    db.commit()
    r = client.post("/api/v1/auth/login", json={"email": seeded.member.email, "password": PASSWORD})
    assert r.status_code == 401


def test_login_is_rate_limited(client: TestClient, seeded: Seeded) -> None:
    limit = get_settings().login_rate_limit_attempts
    for _ in range(limit):
        assert client.post("/api/v1/auth/login", json={"email": seeded.admin.email, "password": "x"}).status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": seeded.admin.email, "password": PASSWORD})
    assert r.status_code == 429


def test_failed_and_successful_logins_are_audited(client: TestClient, seeded: Seeded, db: Session) -> None:
    client.post("/api/v1/auth/login", json={"email": seeded.admin.email, "password": "nope"})
    login(client, seeded.admin.email)
    actions = db.execute(select(AuditEvent.action).order_by(AuditEvent.created_at)).scalars().all()
    assert actions == ["auth.login_failed", "auth.login"]


def test_logout_revokes_session(client: TestClient, seeded: Seeded) -> None:
    login(client, seeded.admin.email)
    token = client.cookies.get("yrfp_session")
    assert client.post("/api/v1/auth/logout").status_code == 204
    client.cookies.set("yrfp_session", token)  # replaying the old cookie must not work
    assert client.get("/api/v1/auth/me").status_code == 401


def test_idle_session_expires(client: TestClient, seeded: Seeded, db: Session) -> None:
    login(client, seeded.admin.email)
    idle = get_settings().session_idle_minutes
    db.execute(update(UserSession).values(last_seen_at=utcnow() - timedelta(minutes=idle + 1)))
    db.commit()
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "session_expired"


def test_absolute_session_expiry(client: TestClient, seeded: Seeded, db: Session) -> None:
    login(client, seeded.admin.email)
    db.execute(update(UserSession).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401


def test_me_requires_authentication(client: TestClient, seeded: Seeded) -> None:
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "unauthenticated"


def test_local_login_disabled_is_rejected(client: TestClient, seeded: Seeded, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(get_settings(), "local_login_enabled", False)
    r = client.post("/api/v1/auth/login", json={"email": seeded.admin.email, "password": PASSWORD})
    assert r.status_code == 403 and r.json()["code"] == "local_login_disabled"


def test_csrf_header_required_for_unsafe_methods(app, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    with TestClient(app) as bare:
        r = bare.post("/api/v1/auth/login", json={"email": seeded.admin.email, "password": PASSWORD})
    assert r.status_code == 403 and r.json()["code"] == "csrf_rejected"


def test_csrf_rejects_foreign_origin(client: TestClient, seeded: Seeded) -> None:
    r = client.post(
        "/api/v1/auth/login",
        json={"email": seeded.admin.email, "password": PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403 and r.json()["detail"] == "Origin not allowed."


def test_allowed_origin_passes_csrf(client: TestClient, seeded: Seeded) -> None:
    r = client.post(
        "/api/v1/auth/login",
        json={"email": seeded.admin.email, "password": PASSWORD},
        headers={"Origin": "http://localhost:5173"},
    )
    assert r.status_code == 204
