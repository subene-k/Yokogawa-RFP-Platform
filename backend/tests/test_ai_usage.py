"""D-090: AI usage / token utilisation endpoint — figures from ai_calls, provider split, permission."""

from __future__ import annotations

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.conftest import Seeded
from tests.test_library import user_client
from yrfp.models import AiCall


def _call(
    seeded: Seeded, skill: str, provider: str, model: str, i: int, o: int, cost: str, status: str = "ok"
) -> AiCall:
    return AiCall(tenant_id=seeded.tenant_id, skill=skill, tier="standard", provider=provider, model=model,
                  status=status, input_tokens=i, output_tokens=o, cost_usd=Decimal(cost), latency_ms=1000)  # fmt: skip


def test_usage_totals_provider_split_and_permission(app, as_admin: TestClient, seeded: Seeded, db: Session) -> None:  # type: ignore[no-untyped-def]
    db.add_all(
        [
            _call(seeded, "chat", "local", "local/qwen3:4b", 1200, 150, "0"),
            _call(seeded, "chat", "local", "local/qwen3:4b", 800, 100, "0"),
            _call(seeded, "rfp-summary", "anthropic", "claude-haiku-5-5", 5000, 900, "0.0095"),
            _call(seeded, "file-explainer", "cache", "local/qwen3:4b", 0, 0, "0"),
            _call(seeded, "rfp-summary", "anthropic", "claude-haiku-5-5", 0, 0, "0", status="error"),
            AiCall(
                tenant_id=seeded.tenant_id,
                skill="embed",
                tier="embedding",
                provider="local",
                model="bge-m3",
                status="ok",
                input_tokens=0,
                output_tokens=0,
                cost_usd=Decimal(0),
            ),
        ]
    )
    db.commit()
    u = as_admin.get("/api/v1/ai/usage?days=7").json()
    assert u["totals"]["calls"] == 5 and u["totals"]["failed"] == 1  # embeddings excluded
    assert u["totals"]["inputTokens"] == 7000 and u["totals"]["outputTokens"] == 1150
    providers = {r["key"]: r for r in u["byProvider"]}
    assert providers["local"]["calls"] == 2 and providers["anthropic"]["costUsd"] == 0.0095
    assert u["localShare"] == 0.75  # 3 of 4 answered requests: local or cache
    assert {r["key"] for r in u["bySkill"]} == {"chat", "rfp-summary", "file-explainer"}
    assert u["todayCostUsd"] == 0.0095 and u["recentErrors"][0]["skill"] == "rfp-summary"
    member = user_client(app, seeded.member.email)  # team member: no view_analytics
    assert member.get("/api/v1/ai/usage").status_code == 403
