"""OIDC flow against an in-process fake identity provider (httpx MockTransport + real RSA signatures)."""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey
from pydantic import SecretStr
from sqlalchemy.orm import Session

from tests.conftest import Seeded
from yrfp.auth.oidc import OidcClient, OidcError, set_oidc_client
from yrfp.core.config import get_settings
from yrfp.models import User

ISSUER = "https://idp.example.test"
CLIENT_ID = "yrfp-test"


class FakeIdP:
    def __init__(self) -> None:
        self.key = RSAKey.generate_key(2048, parameters={"kid": "k1", "use": "sig", "alg": "RS256"})
        self.claims: dict[str, Any] = {}
        self.nonce_override: str | None = None
        self.last_token_request: dict[str, list[str]] = {}

    def id_token(self, nonce: str) -> str:
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "iat": now,
            "exp": now + 300,
            "nonce": self.nonce_override or nonce,
            **self.claims,
        }
        return jwt.encode({"alg": "RS256", "kid": "k1"}, claims, self.key)

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(
                200,
                json={
                    "issuer": ISSUER,
                    "authorization_endpoint": f"{ISSUER}/authorize",
                    "token_endpoint": f"{ISSUER}/token",
                    "jwks_uri": f"{ISSUER}/jwks",
                },
            )
        if request.url.path == "/jwks":
            return httpx.Response(200, json=KeySet([self.key]).as_dict(private=False))
        if request.url.path == "/token":
            self.last_token_request = parse_qs(request.content.decode())
            return httpx.Response(200, json={"id_token": self.id_token(self.pending_nonce), "token_type": "Bearer"})
        return httpx.Response(404)

    pending_nonce = ""


@pytest.fixture
def idp(monkeypatch) -> FakeIdP:  # type: ignore[no-untyped-def]
    settings = get_settings()
    monkeypatch.setattr(settings, "oidc_issuer", ISSUER)
    monkeypatch.setattr(settings, "oidc_client_id", CLIENT_ID)
    monkeypatch.setattr(settings, "oidc_client_secret", SecretStr("client-secret"))
    fake = FakeIdP()
    set_oidc_client(OidcClient(settings, http=httpx.Client(transport=httpx.MockTransport(fake.handler))))
    yield fake
    set_oidc_client(None)


def _start(client: TestClient, idp: FakeIdP) -> tuple[str, str]:
    r = client.get("/api/v1/auth/oidc/login", follow_redirects=False)
    assert r.status_code == 302
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["code_challenge_method"] == ["S256"] and q["client_id"] == [CLIENT_ID]
    idp.pending_nonce = q["nonce"][0]
    return q["state"][0], q["nonce"][0]


def test_oidc_login_links_provisioned_user_and_creates_session(
    client: TestClient, seeded: Seeded, idp: FakeIdP, db: Session
) -> None:
    idp.claims = {"sub": "idp-sub-001", "email": seeded.manager.email}
    state, _ = _start(client, idp)
    r = client.get(f"/api/v1/auth/oidc/callback?code=abc&state={state}", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].endswith("/")
    assert "code_verifier" in idp.last_token_request  # PKCE verifier sent on exchange
    assert client.get("/api/v1/auth/me").json()["email"] == seeded.manager.email
    db.expire_all()
    assert db.get(User, seeded.manager.id).idp_subject == "idp-sub-001"


def test_oidc_rejects_state_mismatch(client: TestClient, seeded: Seeded, idp: FakeIdP) -> None:
    idp.claims = {"sub": "s", "email": seeded.manager.email}
    _start(client, idp)
    r = client.get("/api/v1/auth/oidc/callback?code=abc&state=forged", follow_redirects=False)
    assert "error=sso_failed" in r.headers["location"]
    assert client.get("/api/v1/auth/me").status_code == 401


def test_oidc_rejects_nonce_mismatch(client: TestClient, seeded: Seeded, idp: FakeIdP) -> None:
    idp.claims = {"sub": "s", "email": seeded.manager.email}
    idp.nonce_override = "replayed-nonce"
    state, _ = _start(client, idp)
    r = client.get(f"/api/v1/auth/oidc/callback?code=abc&state={state}", follow_redirects=False)
    assert "error=sso_failed" in r.headers["location"]


def test_oidc_rejects_unprovisioned_user(client: TestClient, seeded: Seeded, idp: FakeIdP) -> None:
    idp.claims = {"sub": "s2", "email": "stranger@example.com"}
    state, _ = _start(client, idp)
    r = client.get(f"/api/v1/auth/oidc/callback?code=abc&state={state}", follow_redirects=False)
    assert "error=not_provisioned" in r.headers["location"]
    assert client.get("/api/v1/auth/me").status_code == 401


def test_id_token_signed_by_other_key_is_rejected(seeded: Seeded, idp: FakeIdP) -> None:
    other = RSAKey.generate_key(2048, parameters={"kid": "k1"})
    now = int(time.time())
    token = jwt.encode(
        {"alg": "RS256", "kid": "k1"},
        {"iss": ISSUER, "aud": CLIENT_ID, "sub": "x", "exp": now + 60, "nonce": "n"},
        other,
    )
    client = OidcClient(get_settings(), http=httpx.Client(transport=httpx.MockTransport(idp.handler)))
    with pytest.raises(OidcError):
        client.validate_id_token(token, expected_nonce="n")


def test_oidc_not_configured(client: TestClient, seeded: Seeded) -> None:
    r = client.get("/api/v1/auth/oidc/login", follow_redirects=False)
    assert r.status_code == 400 and r.json()["code"] == "oidc_not_configured"
