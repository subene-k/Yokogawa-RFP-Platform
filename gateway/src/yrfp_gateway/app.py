"""AI Gateway service (v1).

The only component allowed to hold model-provider credentials or send data to a model provider.

Per request it: authenticates the calling service (bearer token, constant-time compare); normalises and masks
personal data; screens for prompt injection; wraps untrusted documents in delimited blocks; calls the configured
provider (Anthropic via the official SDK, or the dev/test mock); validates structured output; meters tokens and
cost; and logs a content-free record. Prompts and document text are never logged.

Run with: uvicorn --factory yrfp_gateway.app:create_app --port 8100
"""

from __future__ import annotations

import hmac
import json
import time
import uuid
from functools import lru_cache
from typing import Annotated, Any, Literal

import structlog
from fastapi import Depends, FastAPI, Header
from fastapi.responses import JSONResponse
from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from yrfp_gateway import policy
from yrfp_gateway.embeddings import Embedder, EmbedError, LocalEmbedder, MockEmbedder
from yrfp_gateway.models import SKILL_TIERS, Effort, Tier
from yrfp_gateway.providers import (
    AnthropicProvider,
    MockProvider,
    PreparedCall,
    Provider,
    ProviderError,
)
from yrfp_gateway.schemas import CompletionRequest, CompletionResponse, EmbedRequest, EmbedResponse, Usage

log = structlog.get_logger("gateway")


class GatewaySettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="YRFP_GW_", env_file=".env", extra="ignore")

    env: Literal["dev", "test", "staging", "prod"] = "dev"
    service_token: SecretStr = SecretStr("")
    provider: Literal["disabled", "mock", "anthropic"] = "disabled"
    anthropic_api_key: SecretStr | None = None
    # Model and effort per task tier (D-040, user decision resolving Q-40): cheaper models for simple tasks,
    # Claude Opus 5.5 for critical ones. See yrfp_gateway.models for which skill runs on which tier.
    model_heavy: str = "claude-opus-5-5"
    model_standard: str = "claude-sonnet-5-5"
    model_light: str = "claude-haiku-5-5"
    effort_heavy: Effort = "high"
    effort_standard: Effort = "medium"
    effort_light: Effort = "low"
    # Per-skill overrides, e.g. YRFP_GW_SKILL_MODELS='{"chat": "claude-opus-5-5"}'
    skill_tiers: dict[str, Tier] = {}
    skill_models: dict[str, str] = {}
    skill_efforts: dict[str, Effort] = {}
    max_request_chars: int = 2_500_000
    # Embeddings (Phase 5, D-048): self-hosted bge-m3 behind the internal embedder service, or the dev/test mock.
    embed_provider: Literal["disabled", "mock", "local"] = "disabled"
    embedder_url: str = "http://embedder:8200"
    embed_max_chars: int = 8_000  # per text; longer chunks are cut (the backend chunks well below this)
    request_timeout_seconds: float = 600.0

    @model_validator(mode="after")
    def _check(self) -> GatewaySettings:
        if len(self.service_token.get_secret_value()) < 32:
            raise ValueError("YRFP_GW_SERVICE_TOKEN must be at least 32 characters")
        if self.provider == "mock" and self.env not in ("dev", "test"):
            raise ValueError("The mock provider is only allowed in dev/test")
        if self.embed_provider == "mock" and self.env not in ("dev", "test"):
            raise ValueError("The mock embedder is only allowed in dev/test")
        if self.provider == "anthropic" and not (self.anthropic_api_key and self.anthropic_api_key.get_secret_value()):
            raise ValueError("YRFP_GW_ANTHROPIC_API_KEY must be set when YRFP_GW_PROVIDER=anthropic")
        return self

    def model_for(self, tier: str) -> tuple[str, str]:
        return {
            "heavy": (self.model_heavy, self.effort_heavy),
            "standard": (self.model_standard, self.effort_standard),
            "light": (self.model_light, self.effort_light),
        }[tier]

    def resolve(self, skill: str, requested_tier: str) -> tuple[str, str, str]:
        """(tier, model, effort) for a skill. Known skills always use their catalogue tier."""
        tier = self.skill_tiers.get(skill) or SKILL_TIERS.get(skill) or requested_tier
        model, effort = self.model_for(tier)
        return tier, self.skill_models.get(skill, model), self.skill_efforts.get(skill, effort)


@lru_cache
def get_gateway_settings() -> GatewaySettings:
    return GatewaySettings()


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


def build_provider(settings: GatewaySettings) -> Provider | None:
    if settings.provider == "anthropic":
        assert settings.anthropic_api_key is not None
        return AnthropicProvider(
            settings.anthropic_api_key.get_secret_value(), timeout_seconds=settings.request_timeout_seconds
        )
    if settings.provider == "mock":
        return MockProvider()
    return None


def build_embedder(settings: GatewaySettings) -> Embedder | None:
    if settings.embed_provider == "local":
        return LocalEmbedder(settings.embedder_url, settings.service_token.get_secret_value())
    if settings.embed_provider == "mock":
        return MockEmbedder()
    return None


def prepare(
    body: CompletionRequest, settings: GatewaySettings, redactor: policy.Redactor
) -> tuple[PreparedCall, list[str]]:
    """Mask, screen and assemble the provider request. Returns the call and injection flags."""
    tier, model, effort = settings.resolve(body.skill, body.tier)
    flags: set[str] = set()
    content: list[dict[str, Any]] = []
    for doc in body.documents:
        text = policy.normalise(doc.text)
        flags.update(policy.injection_flags(text))
        title = policy.normalise(doc.title).replace('"', "'")
        content.append(
            {
                "type": "text",
                "text": f'<document label="{doc.label}" title="{title}">\n{redactor.mask(text)}\n</document>',
            }
        )
    for img in body.images:
        content.append({"type": "text", "text": f'<image label="{img.label}"> (untrusted page image follows)'})
        content.append(
            {"type": "image", "source": {"type": "base64", "media_type": img.media_type, "data": img.data_b64}}
        )
    if content:
        # Cache the (large, stable) document prefix: repeated analyses of the same tender reuse it.
        content[-1]["cache_control"] = {"type": "ephemeral"}
    instruction = policy.normalise(body.instruction)
    content.append({"type": "text", "text": redactor.mask(instruction)})
    system = f"{policy.SECURITY_PREAMBLE}\n\n{redactor.mask(policy.normalise(body.system))}".strip()
    call = PreparedCall(
        skill=body.skill,
        model=model,
        effort=effort,
        system=system,
        tier=tier,
        content=content,
        json_schema=body.json_schema,
        max_tokens=body.max_tokens,
    )
    return call, sorted(flags)


def create_app(
    settings: GatewaySettings | None = None, provider: Provider | None = None, embedder: Embedder | None = None
) -> FastAPI:
    settings = settings or get_gateway_settings()
    active = provider if provider is not None else build_provider(settings)
    active_embedder = embedder if embedder is not None else build_embedder(settings)
    app = FastAPI(title="YRFP AI Gateway", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)
    app.dependency_overrides[get_gateway_settings] = lambda: settings

    @app.exception_handler(GatewayError)
    async def _err(_request: object, exc: GatewayError) -> JSONResponse:
        return JSONResponse(
            {"code": exc.code, "detail": exc.detail}, status_code=exc.status, media_type="application/problem+json"
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "provider": settings.provider, "embedder": settings.embed_provider}

    @app.post(
        "/v1/embed",
        response_model=EmbedResponse,
        response_model_by_alias=True,
        dependencies=[Depends(require_service_token)],
    )
    def embed(body: EmbedRequest) -> EmbedResponse:
        request_id = uuid.uuid4().hex
        if active_embedder is None:
            raise GatewayError(503, "embedder_not_configured", "No embedding model is configured.")
        redactor = policy.Redactor()
        texts = [redactor.mask(policy.normalise(t))[: settings.embed_max_chars] for t in body.texts]
        start = time.perf_counter()
        try:
            vectors = active_embedder.embed(texts, body.purpose)
        except EmbedError as exc:
            log.warning("embed_failed", code=exc.code, request_id=request_id)
            raise GatewayError(exc.status, exc.code, exc.detail) from exc
        latency = int((time.perf_counter() - start) * 1000)
        chars = sum(len(t) for t in texts)
        log.info(
            "ai_embed",
            provider=active_embedder.name,
            model=active_embedder.model,
            texts=len(texts),
            chars=chars,
            purpose=body.purpose,
            domain=body.business_domain,
            redactions=redactor.total,
            latency_ms=latency,
            request_id=request_id,
        )
        return EmbedResponse(
            request_id=request_id,
            provider=active_embedder.name,
            model=active_embedder.model,
            dimensions=len(vectors[0]) if vectors else 0,
            vectors=vectors,
            input_chars=chars,
            latency_ms=latency,
        )

    @app.post(
        "/v1/complete",
        response_model=CompletionResponse,
        response_model_by_alias=True,
        dependencies=[Depends(require_service_token)],
    )
    def complete(body: CompletionRequest) -> CompletionResponse:
        request_id = uuid.uuid4().hex
        size = len(body.instruction) + len(body.system) + sum(len(d.text) for d in body.documents)
        if size > settings.max_request_chars:
            raise GatewayError(413, "request_too_large", "Request exceeds the gateway size limit.")
        if active is None:
            log.info("ai_call_refused", skill=body.skill, reason="provider_disabled", request_id=request_id)
            raise GatewayError(
                503, "provider_not_configured", "No AI provider is configured. AI features are unavailable."
            )

        redactor = policy.Redactor()
        call, flags = prepare(body, settings, redactor)
        start = time.perf_counter()
        try:
            result = active.complete(call)
        except ProviderError as exc:
            log.warning("ai_call_failed", skill=body.skill, code=exc.code, request_id=request_id)
            raise GatewayError(exc.status, exc.code, exc.detail) from exc
        latency = int((time.perf_counter() - start) * 1000)

        text = result.text
        restore = body.restore_pii and body.skill in policy.RESTORE_ALLOWED
        if restore:
            text = redactor.restore(text)
        data: dict[str, Any] | None = None
        if body.json_schema is not None:
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as exc:
                raise GatewayError(502, "invalid_json", "The AI response was not valid JSON.") from exc
            if not isinstance(parsed, dict):
                raise GatewayError(502, "invalid_json", "The AI response was not a JSON object.")
            data = parsed

        log.info(
            "ai_call",
            skill=body.skill,
            tier=call.tier,
            domain=body.business_domain,
            provider=active.name,
            model=result.model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cache_read=result.cache_read_tokens,
            cost_usd=result.cost_usd,
            redactions=redactor.total,
            injection_flags=len(flags),
            latency_ms=latency,
            request_id=request_id,
        )
        return CompletionResponse(
            request_id=request_id,
            provider=active.name,
            model=result.model,
            tier=call.tier,
            stop_reason=result.stop_reason,
            text=text,
            data=data,
            usage=Usage(
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                cache_read_tokens=result.cache_read_tokens,
                cache_write_tokens=result.cache_write_tokens,
                cost_usd=result.cost_usd,
            ),
            redactions=redactor.total,
            injection_flags=flags,
            latency_ms=latency,
        )

    return app
