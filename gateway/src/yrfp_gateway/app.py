"""AI Gateway service (v1).

The only component allowed to hold model-provider credentials or send data to a model provider.

Per request it: authenticates the calling service (bearer token, constant-time compare); normalises and masks
personal data; screens for prompt injection; wraps untrusted documents in delimited blocks; calls the configured
provider (Anthropic via the official SDK, or the dev/test mock); validates structured output; meters tokens and
cost; and logs a content-free record. Prompts and document text are never logged.

Run with: uvicorn --factory yrfp_gateway.app:create_app --port 8100
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from collections import OrderedDict
from functools import lru_cache
from typing import Annotated, Any, Literal

import structlog
from fastapi import Depends, FastAPI, Header
from fastapi.responses import JSONResponse
from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from yrfp_gateway import policy
from yrfp_gateway.embeddings import Embedder, EmbedError, LocalEmbedder, MockEmbedder
from yrfp_gateway.local import HybridProvider, OllamaProvider
from yrfp_gateway.models import SKILL_TIERS, Effort, Tier
from yrfp_gateway.providers import (
    AnthropicProvider,
    MockProvider,
    PreparedCall,
    Provider,
    ProviderError,
    ProviderResult,
)
from yrfp_gateway.schemas import CompletionRequest, CompletionResponse, EmbedRequest, EmbedResponse, Usage

log = structlog.get_logger("gateway")


PRODUCTION_MODELS = {"heavy": "claude-opus-5-5", "standard": "claude-sonnet-5-5", "light": "claude-haiku-5-5"}
DEV_MODELS = {"heavy": "claude-haiku-5-5", "standard": "claude-haiku-5-5", "light": "claude-haiku-5-5"}


class GatewaySettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="YRFP_GW_", env_file=".env", extra="ignore")

    env: Literal["dev", "test", "staging", "prod"] = "dev"
    service_token: SecretStr = SecretStr("")
    # hybrid (D-089): light / standard skills on the local model, heavy skills on Claude with local fallback.
    provider: Literal["disabled", "mock", "anthropic", "local", "hybrid"] = "disabled"
    anthropic_api_key: SecretStr | None = None
    local_url: str = "http://ollama:11434"
    local_model: str = "qwen3:4b"
    local_num_ctx: int = 8192
    local_max_output: int = 4096
    local_timeout_seconds: float = 900.0
    local_tiers: list[str] = ["light", "standard"]
    local_skills: list[str] = []  # extra skills forced local
    cloud_skills: list[str] = []  # skills forced to Claude
    fallback_to_local: bool = True
    # Claude prompt caching of the document prefix, for skills that resend the same documents.
    prompt_cache_skills: list[str] = ["rfp-summary", "extract-rfp-requirements", "assess-compliance"]
    # Identical requests of deterministic skills are answered from a small in-memory cache (no tokens spent).
    response_cache_size: int = 256
    cacheable_skills: list[str] = [
        "file-explainer",
        "auto-tag",
        "template-analysis",
        "rfp-summary",
        "extract-rfp-requirements",
        "assess-compliance",
        "derive-key-dates",
        "classify-section",
    ]
    # Model and effort per task tier (D-040, user decision resolving Q-40): cheaper models for simple tasks,
    # Claude Opus 5.5 for critical ones. See yrfp_gateway.models for which skill runs on which tier.
    # Model profile (D-093): "dev" = Claude Haiku 5.5 for every tier (cheap development and testing), "production" =
    # the D-040 mapping. Default: dev in the dev / test environments, production in staging / prod. Each tier can still
    # be set explicitly with YRFP_GW_MODEL_HEAVY / _STANDARD / _LIGHT.
    model_profile: Literal["dev", "production"] | None = None
    model_heavy: str | None = None
    model_standard: str | None = None
    model_light: str | None = None
    # Token optimisation (D-090): adaptive thinking at "medium" for heavy skills; extraction keeps "high" (a missed
    # requirement is expensive). Summaries at "high" spent ~9.5k output tokens, mostly thinking.
    effort_heavy: Effort = "medium"
    effort_standard: Effort = "medium"
    effort_light: Effort = "low"
    # Per-skill overrides, e.g. YRFP_GW_SKILL_MODELS='{"chat": "claude-opus-5-5"}'
    skill_tiers: dict[str, Tier] = {}
    skill_models: dict[str, str] = {}
    skill_efforts: dict[str, Effort] = {"extract-rfp-requirements": "high"}
    max_request_chars: int = 2_500_000
    # Phase 11 guard: document skills need at least this many letters / digits of document text.
    min_document_chars: int = 12
    # Embeddings (Phase 5, D-048): self-hosted bge-m3 behind the internal embedder service, or the dev/test mock.
    embed_provider: Literal["disabled", "mock", "local"] = "disabled"
    embedder_url: str = "http://embedder:8200"
    embed_max_chars: int = 8_000  # per text; longer chunks are cut (the backend chunks well below this)
    request_timeout_seconds: float = 600.0

    @field_validator("model_profile", "model_heavy", "model_standard", "model_light", mode="before")
    @classmethod
    def _empty_is_default(cls, v: object) -> object:
        return None if v == "" else v  # Compose passes unset variables as empty strings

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

    @property
    def profile(self) -> str:
        return self.model_profile or ("dev" if self.env in ("dev", "test") else "production")

    def model_for(self, tier: str) -> tuple[str, str]:
        defaults = PRODUCTION_MODELS if self.profile == "production" else DEV_MODELS
        chosen = {"heavy": self.model_heavy, "standard": self.model_standard, "light": self.model_light}[tier]
        effort = {"heavy": self.effort_heavy, "standard": self.effort_standard, "light": self.effort_light}[tier]
        return chosen or defaults[tier], effort

    def resolve(self, skill: str, requested_tier: str) -> tuple[str, str, str]:
        """(tier, model, effort) for a skill. Known skills always use their catalogue tier."""
        tier = self.skill_tiers.get(skill) or SKILL_TIERS.get(skill) or requested_tier
        model, effort = self.model_for(tier)
        return tier, self.skill_models.get(skill, model), self.skill_efforts.get(skill, effort)


@lru_cache
def get_gateway_settings() -> GatewaySettings:
    return GatewaySettings()


class GatewayError(Exception):
    def __init__(self, status: int, code: str, detail: str, usage: dict[str, Any] | None = None) -> None:
        self.status, self.code, self.detail, self.usage = status, code, detail, usage


def require_service_token(
    authorization: Annotated[str | None, Header()] = None,
    settings: GatewaySettings = Depends(get_gateway_settings),  # noqa: B008
) -> None:
    expected = settings.service_token.get_secret_value()
    supplied = (authorization or "").removeprefix("Bearer ").strip()
    if not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise GatewayError(401, "unauthorised", "Valid service token required.")


def build_local(settings: GatewaySettings) -> OllamaProvider:
    return OllamaProvider(
        settings.local_url,
        settings.local_model,
        num_ctx=settings.local_num_ctx,
        max_output=settings.local_max_output,
        timeout_seconds=settings.local_timeout_seconds,
    )


def build_provider(settings: GatewaySettings) -> Provider | None:
    if settings.provider in ("local", "hybrid"):
        key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else ""
        cloud = (
            AnthropicProvider(key, timeout_seconds=settings.request_timeout_seconds)
            if settings.provider == "hybrid" and key
            else None
        )
        return HybridProvider(
            build_local(settings),
            cloud,
            local_tiers=frozenset(settings.local_tiers),
            local_skills=frozenset(settings.local_skills),
            cloud_skills=frozenset(settings.cloud_skills),
            fallback_to_local=settings.fallback_to_local,
        )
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
    if content and body.skill in settings.prompt_cache_skills:
        # Cache the (large, stable) document prefix only where it is reused (re-analysis of the same tender, batches
        # over the same documents). A cache write costs 25% more than plain input, so one-off prompts (chat, drafts,
        # tags) are not cached (D-090).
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


def _cache_key(call: PreparedCall) -> str:
    """Hash of everything that determines the answer (masked content; no clear-text personal data is kept)."""
    content = [{k: v for k, v in c.items() if k != "cache_control"} for c in call.content]
    raw = json.dumps([call.skill, call.model, call.system, content, call.json_schema, call.max_tokens], sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def create_app(
    settings: GatewaySettings | None = None, provider: Provider | None = None, embedder: Embedder | None = None
) -> FastAPI:
    settings = settings or get_gateway_settings()
    active = provider if provider is not None else build_provider(settings)
    active_embedder = embedder if embedder is not None else build_embedder(settings)
    cache: OrderedDict[str, ProviderResult] = OrderedDict()
    app = FastAPI(title="YRFP AI Gateway", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)
    app.dependency_overrides[get_gateway_settings] = lambda: settings

    @app.exception_handler(GatewayError)
    async def _err(_request: object, exc: GatewayError) -> JSONResponse:
        body: dict[str, Any] = {"code": exc.code, "detail": exc.detail}
        if exc.usage:
            body["usage"] = exc.usage  # billed although unusable: the backend meters it
        return JSONResponse(body, status_code=exc.status, media_type="application/problem+json")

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

        if (
            body.skill in policy.DOCUMENT_SKILLS
            and sum(policy.meaningful_chars(d.text) for d in body.documents) < settings.min_document_chars
        ):
            log.info("ai_call_refused", skill=body.skill, reason="insufficient_text", request_id=request_id)
            raise GatewayError(
                422, "insufficient_text", "The document has too little readable text for the AI to work with."
            )

        redactor = policy.Redactor()
        call, flags = prepare(body, settings, redactor)
        start = time.perf_counter()
        key = _cache_key(call) if body.skill in settings.cacheable_skills and settings.response_cache_size else None
        cached = cache.get(key) if key else None
        if cached is not None:
            cache.move_to_end(key)  # type: ignore[arg-type]
            result = ProviderResult(
                model=cached.model,
                stop_reason=cached.stop_reason,
                text=cached.text,
                input_tokens=0,
                output_tokens=0,
                cache_read_tokens=0,
                cache_write_tokens=0,
                cost_usd=0.0,
                provider="cache",
            )
        else:
            try:
                result = active.complete(call)
            except ProviderError as exc:
                log.warning("ai_call_failed", skill=body.skill, code=exc.code, request_id=request_id)
                raise GatewayError(exc.status, exc.code, exc.detail, getattr(exc, "usage", None)) from exc
            if key:
                cache[key] = result
                while len(cache) > settings.response_cache_size:
                    cache.popitem(last=False)
        latency = int((time.perf_counter() - start) * 1000)
        provider_name = result.provider or active.name
        echo = policy.prompt_echo(result.text)
        if echo:
            if key:
                cache.pop(key, None)
            log.warning(
                "ai_output_rejected",
                skill=body.skill,
                provider=provider_name,
                patterns=len(echo),
                request_id=request_id,
            )
            raise GatewayError(502, "output_rejected", "The AI answer described the request instead of the document.")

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
            provider=provider_name,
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
            provider=provider_name,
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
