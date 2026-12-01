"""Minimal, explicit OIDC authorisation-code flow with PKCE.

Security properties:
* ``state`` (CSRF), ``nonce`` (ID-token replay) and the PKCE ``code_verifier`` are generated per login and
  kept in a short-lived, signed, HttpOnly cookie; they are checked with constant-time comparison.
* The ID token signature is verified against the provider's JWKS; ``iss``, ``aud``, ``exp`` and ``nonce``
  are validated. Only asymmetric algorithms are accepted.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from typing import Any
from urllib.parse import urlencode

import httpx
from itsdangerous import BadSignature, URLSafeTimedSerializer
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet

from yrfp.core.config import Settings

ALLOWED_ALGORITHMS = ["RS256", "RS384", "RS512", "PS256", "ES256", "ES384"]
_DISCOVERY_TTL = 3600.0


class OidcError(Exception):
    pass


class OidcClient:
    STATE_COOKIE = "yrfp_oidc"

    def __init__(self, settings: Settings, http: httpx.Client | None = None) -> None:
        assert settings.oidc_issuer and settings.oidc_client_id and settings.oidc_client_secret
        self.issuer = settings.oidc_issuer.rstrip("/")
        self.client_id = settings.oidc_client_id
        self.client_secret = settings.oidc_client_secret.get_secret_value()
        self.scopes = settings.oidc_scopes
        api_base = settings.public_base_url.rstrip("/")
        self.redirect_uri = f"{api_base}{settings.oidc_redirect_path}"
        self.http = http or httpx.Client(timeout=10.0)
        self._signer = URLSafeTimedSerializer(settings.secret_key.get_secret_value(), salt="yrfp-oidc")
        self._discovery: dict[str, Any] | None = None
        self._discovery_at = 0.0
        self._jwks: KeySet | None = None

    # -- discovery
    def discovery(self) -> dict[str, Any]:
        if self._discovery is None or time.monotonic() - self._discovery_at > _DISCOVERY_TTL:
            resp = self.http.get(f"{self.issuer}/.well-known/openid-configuration")
            if resp.status_code != 200:
                raise OidcError("discovery_failed")
            data: dict[str, Any] = resp.json()
            if data.get("issuer", "").rstrip("/") != self.issuer:
                raise OidcError("issuer_mismatch")
            self._discovery, self._discovery_at, self._jwks = data, time.monotonic(), None
        return self._discovery

    def jwks(self) -> KeySet:
        if self._jwks is None:
            resp = self.http.get(self.discovery()["jwks_uri"])
            if resp.status_code != 200:
                raise OidcError("jwks_failed")
            self._jwks = KeySet.import_key_set(resp.json())
        return self._jwks

    # -- step 1
    def authorization_redirect(self) -> tuple[str, str]:
        state = secrets.token_urlsafe(24)
        nonce = secrets.token_urlsafe(24)
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": self.scopes,
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        url = f"{self.discovery()['authorization_endpoint']}?{urlencode(params)}"
        cookie = self._signer.dumps({"s": state, "n": nonce, "v": verifier})
        return url, cookie

    # -- step 2
    def complete(self, *, code: str, state: str, state_cookie: str) -> dict[str, Any]:
        try:
            saved: dict[str, str] = self._signer.loads(state_cookie, max_age=600)
        except BadSignature as exc:
            raise OidcError("bad_state_cookie") from exc
        if not hmac.compare_digest(saved.get("s", ""), state):
            raise OidcError("state_mismatch")

        resp = self.http.post(
            self.discovery()["token_endpoint"],
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.redirect_uri,
                "code_verifier": saved["v"],
            },
            auth=(self.client_id, self.client_secret),
        )
        if resp.status_code != 200:
            raise OidcError("token_exchange_failed")
        id_token = resp.json().get("id_token")
        if not id_token:
            raise OidcError("missing_id_token")
        return self.validate_id_token(id_token, expected_nonce=saved["n"])

    def validate_id_token(self, id_token: str, *, expected_nonce: str) -> dict[str, Any]:
        try:
            token = jwt.decode(id_token, self.jwks(), algorithms=ALLOWED_ALGORITHMS)
            registry = jwt.JWTClaimsRegistry(
                iss={"essential": True, "value": self.discovery()["issuer"]},
                aud={"essential": True, "value": self.client_id},
                sub={"essential": True},
                exp={"essential": True},
                nonce={"essential": True, "value": expected_nonce},
            )
            registry.validate(token.claims)
        except (JoseError, ValueError, KeyError) as exc:
            raise OidcError("invalid_id_token") from exc
        return dict(token.claims)


_client: OidcClient | None = None


def get_oidc_client(settings: Settings) -> OidcClient | None:
    global _client
    if not settings.oidc_enabled:
        return None
    if _client is None:
        _client = OidcClient(settings)
    return _client


def set_oidc_client(client: OidcClient | None) -> None:
    """Test hook."""
    global _client
    _client = client
