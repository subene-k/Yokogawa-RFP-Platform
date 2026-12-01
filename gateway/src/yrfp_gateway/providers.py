"""Model providers behind the gateway.

``AnthropicProvider`` calls Claude through the official Anthropic SDK (decision D-023). ``MockProvider`` is a
deterministic, clearly-labelled test double that returns schema-valid placeholder JSON; configuration refuses it
outside dev/test.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol, cast

import anthropic

from yrfp_gateway.pricing import cost_usd


@dataclass
class PreparedCall:
    """A fully-masked request ready for a provider (no personal data in clear text)."""

    skill: str
    model: str
    effort: str
    system: str
    content: list[dict[str, Any]]
    json_schema: dict[str, Any] | None
    max_tokens: int


@dataclass
class ProviderResult:
    model: str
    stop_reason: str
    text: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: float


class ProviderError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


class Provider(Protocol):
    name: str

    def complete(self, call: PreparedCall) -> ProviderResult: ...


class AnthropicProvider:
    name = "anthropic"
    FALLBACK_BETA = "server-side-fallback-2026-07-01"

    def __init__(self, api_key: str, *, timeout_seconds: float = 600.0, client: Any | None = None) -> None:
        self.client = client or anthropic.Anthropic(api_key=api_key, timeout=timeout_seconds, max_retries=2)

    def complete(self, call: PreparedCall) -> ProviderResult:
        output_config: dict[str, Any] = {"effort": call.effort}
        if call.json_schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": call.json_schema}
        try:
            # Streaming avoids HTTP timeouts on long tender inputs; get_final_message() returns the full response.
            with self.client.beta.messages.stream(
                model=call.model,
                max_tokens=call.max_tokens,
                system=call.system,
                messages=cast(Any, [{"role": "user", "content": call.content}]),
                thinking={"type": "adaptive"},
                output_config=cast(Any, output_config),
                betas=[self.FALLBACK_BETA],
                fallbacks="default",  # server-side refusal fallback (D-024)
            ) as stream:
                message = stream.get_final_message()
        except anthropic.BadRequestError as exc:
            raise ProviderError(
                502, "provider_bad_request", f"The AI provider rejected the request: {exc.message}"
            ) from exc
        except anthropic.AuthenticationError as exc:
            raise ProviderError(502, "provider_auth", "The AI provider rejected the gateway credentials.") from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderError(
                502, "provider_permission", "The AI provider key lacks permission for this model."
            ) from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError(429, "provider_rate_limited", "The AI provider is rate limiting requests.") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(502, "provider_error", f"AI provider error ({exc.status_code}).") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError(503, "provider_unreachable", "The AI provider could not be reached.") from exc

        stop = message.stop_reason or "unknown"
        if stop == "refusal":
            details = getattr(message, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            raise ProviderError(422, "provider_refusal", f"The model declined this request (category: {category}).")
        if stop == "max_tokens":
            raise ProviderError(502, "output_truncated", "The AI response was cut off before it finished.")
        text = "".join(str(getattr(b, "text", "")) for b in message.content if getattr(b, "type", "") == "text")
        u = message.usage
        cache_read = getattr(u, "cache_read_input_tokens", 0) or 0
        cache_write = getattr(u, "cache_creation_input_tokens", 0) or 0
        return ProviderResult(
            model=message.model,
            stop_reason=stop,
            text=text,
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_read_tokens=cache_read,
            cache_write_tokens=cache_write,
            cost_usd=cost_usd(message.model, u.input_tokens, u.output_tokens, cache_read, cache_write),
        )


def _placeholder(schema: dict[str, Any]) -> Any:
    """Minimal value that satisfies a JSON schema (enough for the platform's own schemas)."""
    t = schema.get("type")
    if isinstance(t, list):
        return None if "null" in t else _placeholder({**schema, "type": t[0]})
    if "enum" in schema:
        return schema["enum"][0]
    if t == "object":
        props = schema.get("properties", {})
        return {k: _placeholder(v) for k, v in props.items()}
    if t == "array":
        return []
    if t == "string":
        return "[MOCK]"
    if t in ("integer", "number"):
        return 0
    if t == "boolean":
        return False
    return None


class MockProvider:
    """Deterministic test double. Output is clearly labelled [MOCK] and never presented as real analysis."""

    name = "mock"

    def complete(self, call: PreparedCall) -> ProviderResult:
        if call.json_schema is not None:
            text = json.dumps(_placeholder(call.json_schema))
        else:
            instruction = next((c["text"] for c in reversed(call.content) if c.get("type") == "text"), "")
            text = f"[MOCK:{call.skill}] {instruction[:200]}"
        chars = sum(len(c.get("text", "")) for c in call.content)
        return ProviderResult(
            model="mock",
            stop_reason="end_turn",
            text=text,
            input_tokens=chars // 4,
            output_tokens=len(text) // 4,
            cache_read_tokens=0,
            cache_write_tokens=0,
            cost_usd=0.0,
        )
