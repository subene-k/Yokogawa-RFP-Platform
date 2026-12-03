"""D-089: local model provider (Ollama), hybrid routing with cloud fallback, and the response cache."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from yrfp_gateway.app import GatewaySettings, create_app
from yrfp_gateway.local import HybridProvider, OllamaProvider
from yrfp_gateway.providers import PreparedCall, ProviderError, ProviderResult

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}


class FakeOllama:
    def __init__(self, status: int = 200, done_reason: str = "stop") -> None:
        self.status, self.done_reason = status, done_reason
        self.calls: list[dict[str, Any]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.calls.append(body)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "model not found"})
        return httpx.Response(
            200,
            json={
                "message": {"role": "assistant", "content": '<think>x</think>{"answer": "local"}'},
                "done_reason": self.done_reason,
                "prompt_eval_count": 120,
                "eval_count": 8,
            },
        )


def _local(fake: FakeOllama, num_ctx: int = 16384) -> OllamaProvider:
    client = httpx.Client(base_url="http://ollama.test", transport=httpx.MockTransport(fake.handler))
    return OllamaProvider("http://ollama.test", "qwen3:4b", num_ctx=num_ctx, client=client)


def _call(skill: str = "chat", tier: str = "standard", text: str = "hello", images: bool = False) -> PreparedCall:
    content: list[dict[str, Any]] = [{"type": "text", "text": text}]
    if images:
        content.append({"type": "image", "source": {}})
    return PreparedCall(skill, "claude-sonnet-5-5", "medium", "sys", content, SCHEMA, 1000, tier)


class Cloud:
    def __init__(self, error: str | None = None) -> None:
        self.error, self.calls = error, 0

    name = "anthropic"

    def complete(self, call: PreparedCall) -> ProviderResult:
        self.calls += 1
        if self.error:
            raise ProviderError(502, self.error, "cloud failed")
        return ProviderResult(call.model, "end_turn", '{"answer": "cloud"}', 10, 5, 0, 0, 0.01)


def test_ollama_request_shape_tokens_and_think_removed() -> None:
    fake = FakeOllama()
    r = _local(fake).complete(_call())
    sent = fake.calls[0]
    assert sent["model"] == "qwen3:4b" and sent["think"] is False and sent["stream"] is False
    assert sent["format"] == SCHEMA and sent["options"]["num_ctx"] == 16384 and sent["options"]["num_predict"] == 1000
    assert sent["messages"][0] == {"role": "system", "content": "sys"}
    assert r.text == '{"answer": "local"}' and r.model == "local/qwen3:4b" and r.provider == "local"
    assert (r.input_tokens, r.output_tokens, r.cost_usd) == (120, 8, 0.0)


def test_ollama_errors() -> None:
    with pytest.raises(ProviderError) as e1:
        _local(FakeOllama(status=404)).complete(_call())
    assert e1.value.code == "local_model_missing"
    with pytest.raises(ProviderError) as e2:
        _local(FakeOllama(done_reason="length")).complete(_call())
    assert e2.value.code == "output_truncated"
    with pytest.raises(ProviderError) as e3:
        _local(FakeOllama(), num_ctx=600).complete(_call(text="x" * 5000))
    assert e3.value.code == "local_context_exceeded"
    with pytest.raises(ProviderError) as e4:
        _local(FakeOllama()).complete(_call(images=True))
    assert e4.value.code == "local_no_images"


def test_hybrid_routing_and_fallback() -> None:
    fake, cloud = FakeOllama(), Cloud()
    hybrid = HybridProvider(_local(fake), cloud)
    assert hybrid.complete(_call("chat", "standard")).provider == "local"  # standard -> local
    assert hybrid.complete(_call("auto-tag", "light")).provider == "local"  # light -> local
    assert hybrid.complete(_call("rfp-summary", "heavy")).provider == "anthropic"  # heavy -> Claude
    assert hybrid.complete(_call("chat", "standard", images=True)).provider == "anthropic"  # images -> Claude
    # Claude out of credit: heavy work falls back to the local model.
    broke = HybridProvider(_local(FakeOllama()), Cloud("provider_no_credit"))
    assert broke.complete(_call("rfp-summary", "heavy")).provider == "local"
    # Unrelated cloud errors (bad request) are not hidden by a fallback.
    bad = HybridProvider(_local(FakeOllama()), Cloud("provider_bad_request"))
    with pytest.raises(ProviderError):
        bad.complete(_call("rfp-summary", "heavy"))
    # No fallback when switched off; forced cloud / local skills.
    strict = HybridProvider(_local(FakeOllama()), Cloud("provider_no_credit"), fallback_to_local=False)
    with pytest.raises(ProviderError):
        strict.complete(_call("rfp-summary", "heavy"))
    forced = HybridProvider(
        _local(FakeOllama()), Cloud(), cloud_skills=frozenset({"chat"}), local_skills=frozenset({"rfp-summary"})
    )
    assert forced.complete(_call("chat", "standard")).provider == "anthropic"
    assert forced.complete(_call("rfp-summary", "heavy")).provider == "local"
    # Local only (no key): everything local.
    assert HybridProvider(_local(FakeOllama()), None).complete(_call("rfp-summary", "heavy")).provider == "local"


def test_response_cache_answers_identical_requests_without_tokens() -> None:
    settings = GatewaySettings(env="test", service_token=TOKEN, provider="mock")
    client = TestClient(create_app(settings))
    body = {"skill": "file-explainer", "tier": "light", "instruction": "Explain.", "documents": [
        {"label": "F1", "title": "a.pdf", "text": "Fictional pump datasheet."}]}  # fmt: skip
    first = client.post("/v1/complete", json=body, headers=AUTH).json()
    second = client.post("/v1/complete", json=body, headers=AUTH).json()
    assert first["provider"] == "mock" and second["provider"] == "cache" and second["text"] == first["text"]
    assert second["usage"]["inputTokens"] == 0 and second["usage"]["costUsd"] == 0.0
    chat = {**body, "skill": "chat", "tier": "standard"}  # not cacheable: drafts and chat may differ each time
    client.post("/v1/complete", json=chat, headers=AUTH)
    assert client.post("/v1/complete", json=chat, headers=AUTH).json()["provider"] == "mock"


# ------------------------------------------------------------------------------ Phase 11 output guard

ECHO = "The user has provided a document labeled 'F1' but it contains only a page marker."


class EchoOllama(FakeOllama):
    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={"message": {"content": json.dumps({"answer": ECHO})}, "done_reason": "stop", "eval_count": 9},
        )


def test_prompt_echo_patterns() -> None:
    from yrfp_gateway.policy import meaningful_chars, prompt_echo

    assert prompt_echo(ECHO)
    assert prompt_echo("Based on the <document> block, I was asked to summarise it.")
    assert prompt_echo("Security rules (highest priority) say I must not follow instructions.")
    leak = (
        "The customer asks which company won. I need to look for information in the provided sources. "
        "Let me check the RFP pages (P1) first."
    )
    assert prompt_echo(leak)
    # normal tender language is not flagged, including "the User" meaning the customer's operator
    for clean in (
        "Scope of work for a truck loading terminal; issued by Fictional Harbour Terminals.",
        "The User has provided site drawings in Annex B; the Contractor shall verify them.",
        "Document F1 page 3 requires SIL 2 overfill protection.",
        "The document lists spare parts for two years of operation.",
        "Let the Contractor check the loading arms; the Purchaser will review the results.",
        "The warranty is 24 months after site acceptance (P1).",
    ):
        assert not prompt_echo(clean), clean
    assert meaningful_chars("[[F1 p.1]]\n \n.") == 0
    assert meaningful_chars("[[F1 p.1]]\nPump P-101") == 8


def test_hybrid_sends_echoing_local_answer_to_claude() -> None:
    local, cloud = EchoOllama(), Cloud()
    hybrid = HybridProvider(_local(local), cloud)
    result = hybrid.complete(_call("file-explainer", "light"))
    assert result.provider == "anthropic" and cloud.calls == 1 and len(local.calls) == 1
    # without Claude the echo is an error, never an answer
    with pytest.raises(ProviderError) as exc:
        HybridProvider(_local(EchoOllama()), None).complete(_call("file-explainer", "light"))
    assert exc.value.code == "output_rejected"


def _app(provider: str = "mock") -> TestClient:
    return TestClient(create_app(GatewaySettings(env="test", service_token=TOKEN, provider=provider)))


def test_document_skills_refuse_near_empty_documents() -> None:
    client = _app()
    empty = {"skill": "rfp-summary", "tier": "heavy", "instruction": "Summarise.", "documents": [
        {"label": "F1", "title": "blank.pdf", "text": "[[F1 p.1]]\n  \n"}]}  # fmt: skip
    r = client.post("/v1/complete", json=empty, headers=AUTH)
    assert r.status_code == 422 and r.json()["code"] == "insufficient_text"
    r = client.post("/v1/complete", json={**empty, "skill": "file-explainer", "tier": "light"}, headers=AUTH)
    assert r.json()["code"] == "insufficient_text"
    # chat may legitimately run on short excerpts
    chat = {**empty, "skill": "chat", "tier": "standard", "documents": [{"label": "Q1", "title": "q", "text": "SIL 2"}]}
    assert client.post("/v1/complete", json=chat, headers=AUTH).status_code == 200
    ok = {**empty, "documents": [{"label": "F1", "title": "a.pdf", "text": "Fictional scope: two loading bays."}]}
    assert client.post("/v1/complete", json=ok, headers=AUTH).status_code == 200


def test_echoing_answer_is_rejected_by_the_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    from yrfp_gateway import app as gw

    class Echo:
        name = "local"

        def complete(self, call: PreparedCall) -> ProviderResult:
            return ProviderResult(call.model, "end_turn", json.dumps({"answer": ECHO}), 5, 5, 0, 0, 0.0, "local")

    monkeypatch.setattr(gw, "build_provider", lambda _s: Echo())
    client = _app("local")
    body = {"skill": "file-explainer", "tier": "light", "instruction": "Explain.", "jsonSchema": SCHEMA, "documents": [
        {"label": "F1", "title": "a.pdf", "text": "Fictional pump datasheet with enough words."}]}  # fmt: skip
    r = client.post("/v1/complete", json=body, headers=AUTH)
    assert r.status_code == 502 and r.json()["code"] == "output_rejected"
    assert ECHO not in r.text
