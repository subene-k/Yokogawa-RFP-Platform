"""Cross-cutting checks: health, errors, headers, jobs, configuration safety and route protection."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from tests.conftest import Seeded, login
from yrfp.core.config import Settings

# Routes that are intentionally reachable without a session.
PUBLIC_ROUTES = {
    "/api/v1/health/live",
    "/api/v1/health/ready",
    "/api/v1/auth/config",
    "/api/v1/auth/login",
    "/api/v1/auth/logout",
    "/api/v1/auth/oidc/login",
    "/api/v1/auth/oidc/callback",
}


def test_health(client: TestClient) -> None:
    assert client.get("/api/v1/health/live").json() == {"status": "ok"}
    assert client.get("/api/v1/health/ready").json() == {"status": "ok", "database": "ok"}


def test_every_non_public_api_route_requires_authentication(app, client: TestClient, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    """Enumerates every endpoint from the OpenAPI schema and calls it without a session."""
    checked = 0
    for path, ops in app.openapi()["paths"].items():
        if not path.startswith("/api/v1") or path in PUBLIC_ROUTES:
            continue
        concrete = re.sub(r"\{[^}]+\}", "00000000-0000-7000-8000-000000000000", path)
        for method in ops:
            r = client.request(method.upper(), concrete, json={})
            assert r.status_code == 401, f"{method.upper()} {path} returned {r.status_code} without a session"
            checked += 1
    assert checked >= 15


def test_problem_json_and_request_id(client: TestClient) -> None:
    r = client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "abc12345"})
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.headers["x-request-id"] == "abc12345" and r.json()["requestId"] == "abc12345"


def test_security_headers(client: TestClient) -> None:
    h = client.get("/api/v1/health/live").headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
    assert "default-src 'none'" in h["content-security-policy"] and h["cache-control"] == "no-store"


def test_diagnostic_job_runs_through_worker_task(as_admin: TestClient) -> None:
    r = as_admin.post("/api/v1/system/diagnostic-job")
    assert r.status_code == 202
    job = as_admin.get(f"/api/v1/jobs/{r.json()['id']}").json()
    assert job["status"] == "succeeded" and job["progress"] == 100 and job["result"] == {"database": "ok"}


def test_diagnostic_job_requires_admin_and_jobs_are_private(client: TestClient, seeded: Seeded, app) -> None:  # type: ignore[no-untyped-def]
    login(client, seeded.admin.email)
    job_id = client.post("/api/v1/system/diagnostic-job").json()["id"]
    with TestClient(app, headers={"X-Requested-With": "yrfp"}) as other:
        login(other, seeded.manager.email)
        assert other.post("/api/v1/system/diagnostic-job").status_code == 403
        assert other.get(f"/api/v1/jobs/{job_id}").status_code == 404


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"secret_key": "short"}, "at least 32"),
        ({"local_login_enabled": True}, "LOCAL_LOGIN"),
        ({"oidc_issuer": None}, "OIDC must be configured"),
        ({"cookie_secure": False}, "COOKIE_SECURE"),
        ({"allowed_origins": ["*"]}, "Wildcard"),
    ],
)
def test_production_configuration_refuses_unsafe_settings(overrides: dict, message: str) -> None:  # type: ignore[type-arg]
    good = {
        "env": "prod",
        "secret_key": "x" * 40,
        "local_login_enabled": False,
        "cookie_secure": True,
        "oidc_issuer": "https://idp.example",
        "oidc_client_id": "c",
        "oidc_client_secret": "s",
        "allowed_origins": ["https://rfp.example"],
        "virus_scan": "clamav",  # required in prod since Phase 2
    }
    Settings(**good)  # baseline is valid
    with pytest.raises(ValidationError, match=message):
        Settings(**{**good, **overrides})


def test_dev_configuration_requires_a_secret() -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY must be set"):
        Settings(env="dev", secret_key="")
