"""AI Gateway service (Phase 1 skeleton).

Responsibilities implemented now:
* Service-to-service authentication (bearer token, constant-time compare). Browsers never call the gateway.
* Request contract for model calls (skill, tier, domain, messages) with size limits.
* Provider registry: ``disabled`` (default: every call fails with 503, nothing leaves the network) and
  ``mock`` (deterministic test double, refused outside dev/test so it can never masquerade as real output).
* Content-free request logging (skill, tier, domain, sizes, latency) - prompts are never logged.

Added in Phase 3 (see docs/AI_WORKFLOW.md section 2): Claude provider for the Yokogawa-approved endpoint,
PII redaction/restoration, prompt-injection defence, JSON-schema validation, token/cost metering.

Run with: uvicorn --factory yrfp_gateway.app:create_app --port 8100
"""

from __future__ import annotations

import hmac
import time
import uuid
from functools import lru_cache
from typing import Annotated, Literal

import structlog
from fastapi import Depends, FastAPI, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

log = structlog.get_logger("gateway")

Tier = Literal["heavy", "standard", "light"]


class GatewaySettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="YRFP_GW_", env_file=".env", extra="ignore")

    env: Literal["dev", "test", "staging", "prod"] = "dev"
    service_token: SecretStr = SecretStr("")
    provider: Literal["disabled", "mock"] = "disabled"
    max_request_chars: int = 400_000

    @model_validator(mode="after")
    def _check(self) -> GatewaySettings:
        if len(self.service_token.get_secret_value()) < 32:
            raise ValueError("YRFP_GW_SERVICE_TOKEN must be at least 32 characters")
        if self.provider == "mock" and self.env not in ("dev", "test"):
            raise ValueError("The mock provider is only allowed in dev/test")
        return self


@lru_cache
def get_gateway_settings() -> GatewaySettings:
    return GatewaySettings()


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(max_length=400_000)


class CompletionRequest(BaseModel):
    skill: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9\-]*$")
    tier: Tier = "standard"
    business_domain: str | None = Field(default=None, alias="businessDomain", max_length=16)
    rfp_id: uuid.UUID | None = Field(default=None, alias="rfpId")
    user_id: uuid.UUID | None = Field(default=None, alias="userId")
    messages: list[Message] = Field(min_length=1, max_length=50)


class Usage(BaseModel):
    input_chars: int
    output_chars: int


class CompletionResponse(BaseModel):
    provider: str
    text: str
    usage: Usage
    request_id: str


class GatewayError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        self.status, self.code, self.detail = status, code, detail


def require_service_token(
    authorization: Annotated[str | None, Header()] = None,
    settings: GatewaySettings = Depends(get_gateway_settings),  # noqa: B008
) -> None:
    expected = settings.service_token.get_secret_value()
    supplied = (authorization or "").removeprefix("Bearer ").strip()
    if not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise GatewayError(401, "unauthorised", "Valid service token required.")


def create_app(settings: GatewaySettings | None = None) -> FastAPI:
    settings = settings or get_gateway_settings()
    app = FastAPI(title="YRFP AI Gateway", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)
    app.dependency_overrides[get_gateway_settings] = lambda: settings

    @app.exception_handler(GatewayError)
    async def _err(_request: object, exc: GatewayError) -> JSONResponse:
        return JSONResponse(
            {"code": exc.code, "detail": exc.detail}, status_code=exc.status, media_type="application/problem+json"
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "provider": settings.provider}

    @app.post("/v1/complete", response_model=CompletionResponse, dependencies=[Depends(require_service_token)])
    def complete(body: CompletionRequest) -> CompletionResponse:
        request_id = uuid.uuid4().hex
        input_chars = sum(len(m.content) for m in body.messages)
        if input_chars > settings.max_request_chars:
            raise GatewayError(413, "request_too_large", "Request exceeds the gateway size limit.")
        start = time.perf_counter()
        if settings.provider == "disabled":
            log.info(
                "ai_call_refused",
                skill=body.skill,
                tier=body.tier,
                domain=body.business_domain,
                reason="provider_disabled",
                request_id=request_id,
            )
            raise GatewayError(
                503, "provider_not_configured", "No AI provider is configured. AI features are unavailable."
            )
        # provider == "mock": deterministic, clearly labelled test double (dev/test only, enforced above).
        last = body.messages[-1].content
        text = f"[MOCK:{body.skill}] {last[:200]}"
        log.info(
            "ai_call",
            skill=body.skill,
            tier=body.tier,
            domain=body.business_domain,
            provider="mock",
            input_chars=input_chars,
            output_chars=len(text),
            latency_ms=round((time.perf_counter() - start) * 1000, 1),
            request_id=request_id,
        )
        return CompletionResponse(
            provider="mock",
            text=text,
            usage=Usage(input_chars=input_chars, output_chars=len(text)),
            request_id=request_id,
        )

    return app
