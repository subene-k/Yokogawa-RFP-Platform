"""Client for the AI Gateway. The API and workers never talk to a model provider directly.

Every call (success or failure) is recorded in ``ai_calls`` without prompt or document content.
"""

from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

import httpx
import structlog
from sqlalchemy.orm import Session

from yrfp.core.config import Settings
from yrfp.models import AiCall

# Embedder states worth waiting for (model still loading, container restarting).
log = structlog.get_logger(__name__)

TRANSIENT_EMBED_CODES = frozenset({"embedder_loading", "embedder_unreachable"})


class AiUnavailable(Exception):
    """AI is switched off or the gateway has no provider configured."""


class AiError(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code, self.detail = code, detail


@dataclass
class AiDocument:
    label: str
    title: str
    text: str


@dataclass
class AiRequest:
    skill: str
    tier: str
    instruction: str
    system: str = ""
    documents: list[AiDocument] = field(default_factory=list)
    json_schema: dict[str, Any] | None = None
    max_tokens: int = 16000
    restore_pii: bool = False
    # context for metering
    tenant_id: uuid.UUID | None = None
    rfp_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    business_domain_id: uuid.UUID | None = None
    business_domain_code: str | None = None


@dataclass
class AiResult:
    text: str
    data: dict[str, Any] | None
    model: str
    provider: str
    cost_usd: float


@dataclass
class EmbedRequest:
    texts: list[str]
    purpose: str = "document"  # document | query
    tenant_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    rfp_id: uuid.UUID | None = None
    business_domain_id: uuid.UUID | None = None
    business_domain_code: str | None = None


@dataclass
class EmbedResult:
    vectors: list[list[float]]
    model: str


class AiClient(Protocol):
    def complete(self, db: Session, req: AiRequest) -> AiResult: ...

    def embed(self, db: Session, req: EmbedRequest) -> EmbedResult: ...


class GatewayClient:
    def __init__(self, settings: Settings, http: httpx.Client | None = None) -> None:
        self.settings = settings
        token = settings.gateway_service_token.get_secret_value() if settings.gateway_service_token else ""
        self.http = http or httpx.Client(base_url=settings.gateway_url, timeout=settings.ai_timeout_seconds)
        self.headers = {"Authorization": f"Bearer {token}"}

    def embed(self, db: Session, req: EmbedRequest) -> EmbedResult:
        return _embed(self, db, req)

    def complete(self, db: Session, req: AiRequest) -> AiResult:
        if not self.settings.ai_enabled:
            raise AiUnavailable("AI features are switched off for this deployment.")
        _check_budget(db, self.settings, req.tenant_id)
        return self._finish(db, req, self._send(req))

    def complete_many(self, db: Session, reqs: list[AiRequest], workers: int) -> list[AiResult | Exception]:
        """Send independent requests at the same time (HTTP only, in threads); the database work (budget check,
        metering) stays on the caller's thread and session. Results come back in request order; a failed request
        gives its exception in its place."""
        if not self.settings.ai_enabled:
            return [AiUnavailable("AI features are switched off for this deployment.") for _ in reqs]
        try:
            _check_budget(db, self.settings, reqs[0].tenant_id if reqs else None)
        except AiUnavailable as exc:
            return [exc for _ in reqs]
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(reqs) or 1))) as pool:
            sent = list(pool.map(self._send, reqs))
        out: list[AiResult | Exception] = []
        for req, outcome in zip(reqs, sent, strict=True):
            try:
                out.append(self._finish(db, req, outcome))
            except (AiError, AiUnavailable) as exc:
                out.append(exc)
        return out

    def _send(self, req: AiRequest) -> httpx.Response | httpx.HTTPError:
        """The gateway call alone: no database access, safe to run in a worker thread."""
        payload = {
            "skill": req.skill,
            "tier": req.tier,
            "businessDomain": req.business_domain_code,
            "rfpId": str(req.rfp_id) if req.rfp_id else None,
            "userId": str(req.user_id) if req.user_id else None,
            "system": req.system,
            "instruction": req.instruction,
            "documents": [{"label": d.label, "title": d.title[:300], "text": d.text} for d in req.documents],
            "jsonSchema": req.json_schema,
            "maxTokens": req.max_tokens,
            "restorePii": req.restore_pii,
        }
        try:
            return self.http.post("/v1/complete", json=payload, headers=self.headers)
        except httpx.HTTPError as exc:
            return exc

    def _finish(self, db: Session, req: AiRequest, resp: httpx.Response | httpx.HTTPError) -> AiResult:
        if isinstance(resp, httpx.HTTPError):
            _record(db, req, status="error", error_code="gateway_unreachable")
            raise AiError("gateway_unreachable", "The AI gateway could not be reached.") from resp
        body: dict[str, Any] = resp.json() if resp.headers.get("content-type", "").find("json") >= 0 else {}
        if resp.status_code == 503 and body.get("code") == "provider_not_configured":
            _record(db, req, status="error", error_code="provider_not_configured")
            raise AiUnavailable("No AI provider is configured in the gateway.")
        if resp.status_code != 200:
            code = str(body.get("code") or f"http_{resp.status_code}")
            spent = body.get("usage") or {}  # e.g. a cut-off answer is still billed (D-090)
            _record(
                db,
                req,
                status="error",
                error_code=code,
                provider="anthropic" if spent else None,
                model=spent.get("model"),
                input_tokens=int(spent.get("inputTokens", 0) or 0),
                output_tokens=int(spent.get("outputTokens", 0) or 0),
                cache_read=int(spent.get("cacheReadTokens", 0) or 0),
                cache_write=int(spent.get("cacheWriteTokens", 0) or 0),
                cost=float(spent.get("costUsd", 0.0) or 0.0),
            )
            raise AiError(code, str(body.get("detail") or "The AI request failed."))
        usage = body.get("usage", {})
        _record(
            db,
            req,
            status="ok",
            provider=body.get("provider"),
            model=body.get("model"),
            tier=body.get("tier"),
            input_tokens=usage.get("inputTokens", 0),
            output_tokens=usage.get("outputTokens", 0),
            cache_read=usage.get("cacheReadTokens", 0),
            cache_write=usage.get("cacheWriteTokens", 0),
            cost=usage.get("costUsd", 0.0),
            latency=body.get("latencyMs", 0),
            redactions=body.get("redactions", 0),
            injection_flags=len(body.get("injectionFlags", [])),
            request_id=body.get("requestId"),
        )
        return AiResult(
            text=body.get("text", ""),
            data=body.get("data"),
            model=body.get("model", ""),
            provider=body.get("provider", ""),
            cost_usd=float(usage.get("costUsd", 0.0)),
        )


def _embed(self: GatewayClient, db: Session, req: EmbedRequest) -> EmbedResult:
    """Embeddings through the gateway (self-hosted bge-m3 or the dev mock). Metered in ai_calls, content-free."""
    if not self.settings.ai_enabled:
        raise AiUnavailable("AI features are switched off for this deployment.")
    meta = AiRequest(
        skill="embed",
        tier="embedding",
        instruction="",
        tenant_id=req.tenant_id,
        rfp_id=req.rfp_id,
        user_id=req.user_id,
        business_domain_id=req.business_domain_id,
    )
    vectors: list[list[float]] = []
    model = ""
    # Small batches: bge-m3 on CPU needs ~5 s per 3,500-character passage, and several workers share the embedder,
    # so large batches could pass the gateway's request timeout on long documents.
    size = max(1, self.settings.embed_batch_size)
    for start in range(0, len(req.texts), size):
        batch = req.texts[start : start + size]
        payload = {"texts": batch, "purpose": req.purpose, "businessDomain": req.business_domain_code}
        retries = self.settings.embed_retries if req.purpose == "document" else 0
        for attempt in range(retries + 1):
            try:
                resp = self.http.post("/v1/embed", json=payload, headers=self.headers)
            except httpx.HTTPError as exc:
                if attempt < retries:
                    time.sleep(self.settings.embed_retry_seconds)
                    continue
                _record(db, meta, status="error", error_code="gateway_unreachable")
                raise AiError("gateway_unreachable", "The AI gateway could not be reached.") from exc
            body: dict[str, Any] = resp.json() if "json" in resp.headers.get("content-type", "") else {}
            transient = resp.status_code == 503 and body.get("code") in TRANSIENT_EMBED_CODES
            if transient and attempt < retries:
                log.info("embed_retry", code=body.get("code"), attempt=attempt + 1)
                time.sleep(self.settings.embed_retry_seconds)
                continue
            break
        if resp.status_code == 503 and body.get("code") == "embedder_not_configured":
            _record(db, meta, status="error", error_code="embedder_not_configured")
            raise AiUnavailable("No embedding model is configured in the gateway.")
        if resp.status_code != 200:
            code = str(body.get("code") or f"http_{resp.status_code}")
            _record(db, meta, status="error", error_code=code)
            raise AiError(code, str(body.get("detail") or "The embedding request failed."))
        vectors.extend(body["vectors"])
        model = str(body.get("model", ""))
        _record(
            db,
            meta,
            status="ok",
            provider=body.get("provider"),
            model=model,
            input_tokens=int(body.get("inputChars", 0)) // 4,
            latency=body.get("latencyMs", 0),
            request_id=body.get("requestId"),
        )
    return EmbedResult(vectors=vectors, model=model)


def complete_many(ai: AiClient, db: Session, reqs: list[AiRequest], workers: int) -> list[AiResult | Exception]:
    """Independent AI requests at the same time when the client supports it (the gateway client), else one by one.
    Results in request order; a failed request gives its exception in its place."""
    many = getattr(ai, "complete_many", None)
    if many is not None and workers > 1 and len(reqs) > 1:
        return list(many(db, reqs, workers))
    out: list[AiResult | Exception] = []
    for req in reqs:
        try:
            out.append(ai.complete(db, req))
        except (AiError, AiUnavailable) as exc:
            out.append(exc)
    return out


def spent_today(db: Session, tenant_id: uuid.UUID) -> Decimal:
    """Metered AI cost of the current UTC day for a tenant (from ``ai_calls``)."""
    from datetime import UTC, datetime

    from sqlalchemy import func, select

    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    total = db.execute(
        select(func.coalesce(func.sum(AiCall.cost_usd), 0)).where(
            AiCall.tenant_id == tenant_id, AiCall.created_at >= start
        )
    ).scalar_one()
    return Decimal(str(total))


def _check_budget(db: Session, settings: Settings, tenant_id: uuid.UUID | None) -> None:
    """Stop billed AI calls once the tenant's daily budget is used up (live provider guard)."""
    limit = settings.ai_daily_budget_usd
    if not limit or tenant_id is None:
        return
    if spent_today(db, tenant_id) >= Decimal(str(limit)):
        raise AiUnavailable(
            f"The daily AI budget (US${limit:.2f}) is used up. AI features resume tomorrow (UTC) or when an "
            "administrator raises YRFP_AI_DAILY_BUDGET_USD."
        )


def _record(
    db: Session,
    req: AiRequest,
    *,
    status: str,
    error_code: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_read: int = 0,
    cache_write: int = 0,
    cost: float = 0.0,
    latency: int = 0,
    redactions: int = 0,
    injection_flags: int = 0,
    request_id: str | None = None,
    tier: str | None = None,
) -> None:
    if req.tenant_id is None:
        return
    db.add(
        AiCall(
            tenant_id=req.tenant_id,
            rfp_id=req.rfp_id,
            user_id=req.user_id,
            business_domain_id=req.business_domain_id,
            skill=req.skill,
            tier=tier or req.tier,  # the gateway decides the tier per skill (D-040)
            provider=provider,
            model=model,
            status=status,
            error_code=error_code,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_tokens=cache_read,
            cache_write_tokens=cache_write,
            cost_usd=Decimal(str(cost)),
            latency_ms=latency,
            redactions=redactions,
            injection_flags=injection_flags,
            gateway_request_id=request_id,
        )
    )
    if status == "error":
        # Commit failures immediately: the caller usually rolls back on error and the record must survive.
        db.commit()
    else:
        db.flush()


_client: AiClient | None = None


def get_ai_client(settings: Settings) -> AiClient:
    global _client
    if _client is None:
        _client = GatewayClient(settings)
    return _client


def set_ai_client(client: AiClient | None) -> None:
    """Test hook."""
    global _client
    _client = client
