"""Local (on-premises) model provider and the hybrid router (D-089).

``OllamaProvider`` runs an open-weight model (default Qwen3 4B, Apache-2.0) in the ``ollama`` container on the same
host: no data leaves the machine and calls cost nothing. JSON output is constrained by Ollama's structured output
(``format`` = the request's JSON schema); the model's "thinking" mode is switched off to save tokens and time.

``HybridProvider`` sends light and standard skills to the local model and heavy skills (tender summary, requirement
extraction, compliance assessment, AI drafts) to Claude. When Claude cannot answer (no credit, unreachable,
overloaded, rate limited, key problem) the request falls back to the local model if it fits its context window, and
the response says which model answered. Requests the local model cannot take (page images, prompt larger than its
context) go to Claude.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from yrfp_gateway.policy import prompt_echo
from yrfp_gateway.providers import PreparedCall, Provider, ProviderError, ProviderResult

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
# Cloud failures after which a heavy request may run locally instead.
FALLBACK_CODES = frozenset(
    {
        "provider_no_credit",
        "provider_unreachable",
        "provider_overloaded",
        "provider_rate_limited",
        "provider_auth",
        "provider_permission",
        "provider_error",
    }
)
# Local failures after which a local request may go to the cloud instead.
TO_CLOUD_CODES = frozenset(
    {"local_context_exceeded", "local_no_images", "local_unreachable", "local_model_missing", "output_rejected"}
)
CHARS_PER_TOKEN = 3.2  # conservative estimate for mixed English / technical text


def estimate_tokens(text: str) -> int:
    return int(len(text) / CHARS_PER_TOKEN) + 1


class OllamaProvider:
    name = "local"

    def __init__(
        self,
        url: str,
        model: str,
        *,
        num_ctx: int = 16384,
        max_output: int = 4096,
        timeout_seconds: float = 900.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.model, self.num_ctx, self.max_output = model, num_ctx, max_output
        self.http = client or httpx.Client(base_url=url, timeout=timeout_seconds)

    def fits(self, call: PreparedCall) -> bool:
        if any(c.get("type") == "image" for c in call.content):
            return False
        prompt = len(call.system) + sum(len(str(c.get("text", ""))) for c in call.content)
        return int(prompt / CHARS_PER_TOKEN) + min(call.max_tokens, self.max_output) <= self.num_ctx

    def complete(self, call: PreparedCall) -> ProviderResult:
        if any(c.get("type") == "image" for c in call.content):
            raise ProviderError(422, "local_no_images", "The local model cannot read page images.")
        if not self.fits(call):
            raise ProviderError(413, "local_context_exceeded", "The request is too large for the local model.")
        user = "\n\n".join(str(c["text"]) for c in call.content if c.get("type") == "text")
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": call.system}, {"role": "user", "content": user}],
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "options": {
                "num_ctx": self.num_ctx,
                "num_predict": min(call.max_tokens, self.max_output),
                "temperature": 0.2,
            },
        }
        if call.json_schema is not None:
            payload["format"] = call.json_schema
        try:
            resp = self.http.post("/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(504, "local_timeout", "The local model took too long to answer.") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(503, "local_unreachable", "The local model could not be reached.") from exc
        if resp.status_code == 404:
            raise ProviderError(503, "local_model_missing", f"The local model {self.model} is not installed.")
        if resp.status_code >= 400:
            raise ProviderError(502, "local_error", f"Local model error ({resp.status_code}).")
        data = resp.json()
        text = _THINK.sub("", str((data.get("message") or {}).get("content") or "")).strip()
        stop = str(data.get("done_reason") or "stop")
        if stop == "length":
            raise ProviderError(502, "output_truncated", "The AI response was cut off before it finished.")
        return ProviderResult(
            model=f"local/{self.model}",
            stop_reason="end_turn",
            text=text,
            input_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=int(data.get("eval_count") or 0),
            cache_read_tokens=0,
            cache_write_tokens=0,
            cost_usd=0.0,
            provider="local",
        )


class HybridProvider:
    name = "hybrid"

    def __init__(
        self,
        local: OllamaProvider | None,
        cloud: Provider | None,
        *,
        local_tiers: frozenset[str] = frozenset({"light", "standard"}),
        local_skills: frozenset[str] = frozenset(),
        cloud_skills: frozenset[str] = frozenset(),
        fallback_to_local: bool = True,
    ) -> None:
        self.local, self.cloud = local, cloud
        self.local_tiers, self.local_skills, self.cloud_skills = local_tiers, local_skills, cloud_skills
        self.fallback_to_local = fallback_to_local

    def wants_local(self, call: PreparedCall) -> bool:
        if call.skill in self.cloud_skills:
            return False
        return call.skill in self.local_skills or call.tier in self.local_tiers

    def complete(self, call: PreparedCall) -> ProviderResult:
        local_first = self.local is not None and (self.wants_local(call) or self.cloud is None)
        if local_first:
            assert self.local is not None
            try:
                local_result = self.local.complete(call)
                if prompt_echo(local_result.text):
                    # Phase 11 output guard: the small model described the prompt instead of the documents.
                    raise ProviderError(502, "output_rejected", "The AI answer did not describe the document.")
                return local_result
            except ProviderError as exc:
                if self.cloud is None or exc.code not in TO_CLOUD_CODES:
                    raise
        if self.cloud is None:
            raise ProviderError(503, "provider_not_configured", "No AI provider is configured.")
        try:
            result = self.cloud.complete(call)
        except ProviderError as exc:
            if (
                self.fallback_to_local
                and not local_first
                and self.local is not None
                and exc.code in FALLBACK_CODES
                and self.local.fits(call)
            ):
                return self.local.complete(call)
            raise
        result.provider = result.provider or "anthropic"
        return result
