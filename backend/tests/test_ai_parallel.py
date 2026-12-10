"""Speed-ups without quality change: independent AI calls sent at the same time, results kept in order, every call
metered, and one failed call never hides the others. Fictional content only."""

from __future__ import annotations

import json
import threading
import time
from typing import Any

import httpx
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.conftest import Seeded
from yrfp.ai.client import AiError, AiRequest, AiResult, GatewayClient, complete_many
from yrfp.core.config import get_settings
from yrfp.models import AiCall


class SlowGateway:
    """Answers after a short delay and records how many requests were in flight at once."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.active = 0
        self.peak = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = json.loads(request.content)
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        time.sleep(0.2)
        with self.lock:
            self.active -= 1
        if body["instruction"] == "fail":
            return httpx.Response(502, json={"code": "provider_error", "detail": "Fictional provider error."})
        return httpx.Response(
            200,
            json={
                "text": body["instruction"],
                "data": {"echo": body["instruction"]},
                "model": "mock/claude-haiku-5-5",
                "provider": "mock",
                "usage": {"inputTokens": 10, "outputTokens": 5, "costUsd": 0.0},
            },
        )


def _client(monkeypatch, fake: SlowGateway) -> GatewayClient:  # type: ignore[no-untyped-def]
    settings = get_settings()
    monkeypatch.setattr(settings, "ai_enabled", True)
    monkeypatch.setattr(settings, "gateway_service_token", SecretStr("s" * 40))
    return GatewayClient(
        settings, http=httpx.Client(base_url="http://gw.test", transport=httpx.MockTransport(fake.handler))
    )


def _req(seeded: Seeded, text: str) -> AiRequest:
    return AiRequest(skill="file-explainer", tier="light", instruction=text, tenant_id=seeded.tenant_id)  # type: ignore[arg-type]


def test_complete_many_runs_in_parallel_keeps_order_and_meters_every_call(
    monkeypatch, db: Session, seeded: Seeded
) -> None:  # type: ignore[no-untyped-def]
    fake = SlowGateway()
    client = _client(monkeypatch, fake)
    texts = ["one", "two", "fail", "four", "five", "six"]
    started = time.monotonic()
    results = complete_many(client, db, [_req(seeded, t) for t in texts], workers=4)
    elapsed = time.monotonic() - started
    db.commit()

    assert fake.peak > 1 and fake.peak <= 4  # sent at the same time, never more than asked
    assert elapsed < 0.2 * len(texts)  # faster than one by one
    assert isinstance(results[2], AiError) and results[2].code == "provider_error"
    assert [r.data["echo"] for r in results if isinstance(r, AiResult)] == ["one", "two", "four", "five", "six"]
    rows = db.execute(select(AiCall.status, func.count()).group_by(AiCall.status)).all()
    assert dict(rows) == {"ok": 5, "error": 1}  # every call metered, as before


def test_complete_many_one_by_one_when_asked(monkeypatch, db: Session, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    fake = SlowGateway()
    client = _client(monkeypatch, fake)
    results = complete_many(client, db, [_req(seeded, t) for t in ("a", "b", "c")], workers=1)
    assert fake.peak == 1 and [r.data["echo"] for r in results if isinstance(r, AiResult)] == ["a", "b", "c"]
