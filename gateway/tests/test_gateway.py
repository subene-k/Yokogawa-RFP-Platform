from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from yrfp_gateway.app import GatewaySettings, create_app

TOKEN = "t" * 40
BODY = {
    "skill": "rfp-generator",
    "tier": "standard",
    "businessDomain": "DES",
    "messages": [{"role": "user", "content": "Describe the terminal automation system."}],
}


def _client(provider: str = "disabled", env: str = "test") -> TestClient:
    return TestClient(create_app(GatewaySettings(env=env, service_token=TOKEN, provider=provider)))


def test_health() -> None:
    assert _client().get("/health").json() == {"status": "ok", "provider": "disabled"}


@pytest.mark.parametrize("auth", [None, "Bearer wrong", f"Bearer {'t' * 39}", TOKEN[:-1]])
def test_service_token_required(auth: str | None) -> None:
    headers = {"Authorization": auth} if auth else {}
    r = _client("mock").post("/v1/complete", json=BODY, headers=headers)
    assert r.status_code == 401 and r.json()["code"] == "unauthorised"


def test_disabled_provider_refuses_and_sends_nothing() -> None:
    r = _client("disabled").post("/v1/complete", json=BODY, headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 503 and r.json()["code"] == "provider_not_configured"


def test_mock_provider_is_labelled() -> None:
    r = _client("mock").post("/v1/complete", json=BODY, headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200
    body = r.json()
    assert body["provider"] == "mock" and body["text"].startswith("[MOCK:rfp-generator]")


def test_request_validation() -> None:
    bad = {**BODY, "skill": "Bad Skill!"}
    r = _client("mock").post("/v1/complete", json=bad, headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 422


def test_size_limit() -> None:
    app = create_app(GatewaySettings(env="test", service_token=TOKEN, provider="mock", max_request_chars=10))
    r = TestClient(app).post("/v1/complete", json=BODY, headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 413


def test_mock_refused_in_production_and_token_length_enforced() -> None:
    with pytest.raises(ValidationError, match="only allowed in dev/test"):
        GatewaySettings(env="prod", service_token=TOKEN, provider="mock")
    with pytest.raises(ValidationError, match="at least 32"):
        GatewaySettings(env="dev", service_token="short")
