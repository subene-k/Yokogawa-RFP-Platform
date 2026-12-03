"""Phase 10: RFP Eval Instructions (versioned criteria, weights = 100 %), bid-fit scorecards (hand-checked totals,
AI suggestion that never overwrites people), outcome details and win-loss / usage analytics computed from records,
with domain scoping and permissions. Fictional data only."""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import Seeded
from tests.factories import create_rfp
from tests.test_library import FakeGateway, gateway, user_client  # noqa: F401 - fixture
from yrfp.models import AuditEvent, LibraryItem, LibraryItemTag, Rfp, TagValue


class BidFitGateway(FakeGateway):
    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path != "/v1/complete" or body.get("skill") != "bid-fit":
            return super().handler(request)
        self.requests.append({**body, "path": request.url.path})
        crit = next(d["text"] for d in body["documents"] if d["label"] == "CRITERIA")
        labels = re.findall(r"\[(P\d+)\]", crit)
        data = {"scores": [{"pillar": p, "score": 7, "rationale": f"AI view on {p}"} for p in labels]}
        return httpx.Response(200, json={
            "requestId": "b", "provider": "mock", "model": "mock/claude-haiku-5-5", "tier": "standard",
            "stopReason": "end_turn", "text": json.dumps(data), "data": data,
            "usage": {"inputTokens": 10, "outputTokens": 5, "costUsd": 0.0}, "redactions": 0, "injectionFlags": [],
            "latencyMs": 1,
        })  # fmt: skip


@pytest.fixture
def bid_gw(gateway: FakeGateway) -> BidFitGateway:  # noqa: F811
    from yrfp.ai import client as ai_client
    from yrfp.core.config import get_settings

    fake = BidFitGateway()
    ai_client.set_ai_client(
        ai_client.GatewayClient(
            get_settings(), http=httpx.Client(base_url="http://gw.test", transport=httpx.MockTransport(fake.handler))
        )
    )
    return fake


def _criteria(weights: list[float], pillars: int = 2) -> dict[str, Any]:
    return {
        "criteria": [
            {"name": f"Criterion {i}", "weight": w, "minScore": 0, "maxScore": 10,
             "pillars": [{"name": f"Pillar {i}.{j}"} for j in range(pillars)]}
            for i, w in enumerate(weights)
        ],
        "note": "test",
    }  # fmt: skip


# ---------------------------------------------------------------------------------------------- criteria


def test_criteria_default_versions_weights_and_permissions(app, as_admin: TestClient, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    d = as_admin.get("/api/v1/eval-criteria?domain=DES").json()
    assert d["versionNo"] == 1 and d["isCurrent"] and d["canEdit"]
    assert sum(c["weight"] for c in d["criteria"]) == 100 and len(d["criteria"]) == 5
    assert all(c["pillars"] for c in d["criteria"])
    bad = as_admin.put("/api/v1/eval-criteria?domain=DES", json=_criteria([50, 40]))
    assert bad.status_code == 400 and bad.json()["code"] == "weights_not_100"
    dup = _criteria([50, 50])
    dup["criteria"][1]["name"] = "criterion 0"
    assert as_admin.put("/api/v1/eval-criteria?domain=DES", json=dup).json()["code"] == "duplicate_criteria"
    ok = as_admin.put("/api/v1/eval-criteria?domain=DES", json=_criteria([33.34, 33.33, 33.33]))
    assert ok.status_code == 200 and ok.json()["versionNo"] == 2
    versions = as_admin.get("/api/v1/eval-criteria/versions?domain=DES").json()
    assert [(v["versionNo"], v["isCurrent"]) for v in versions] == [(2, True), (1, False)]
    member = user_client(app, seeded.member.email)  # DES team member: may read, not edit
    assert member.get("/api/v1/eval-criteria?domain=DES").status_code == 200
    assert not member.get("/api/v1/eval-criteria?domain=DES").json()["canEdit"]
    assert member.put("/api/v1/eval-criteria?domain=DES", json=_criteria([100])).status_code == 403
    assert member.get("/api/v1/eval-criteria?domain=RSBM").status_code == 404  # not a member of RSBM
    from yrfp.core.db import session_factory

    s = session_factory()()
    try:
        ev = s.execute(select(AuditEvent).where(AuditEvent.action == "eval_criteria.update")).scalar_one()
        assert ev.before == {"version": 1} and ev.after is not None and ev.after["version"] == 2
    finally:
        s.close()


# ---------------------------------------------------------------------------------------------- scorecard


def test_scorecard_totals_versions_and_permissions(app, as_admin: TestClient, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    as_admin.put("/api/v1/eval-criteria?domain=DES", json=_criteria([60, 40]))
    rid = create_rfp(as_admin, types=["DES-TMS"])["rfp"]["id"]
    sc = as_admin.get(f"/api/v1/rfps/{rid}/scorecard").json()
    assert sc["total"] is None and sc["version"] == 0 and sc["canEdit"]
    (c0, c1) = sc["criteria"]["criteria"]
    p = [x["id"] for x in c0["pillars"]] + [x["id"] for x in c1["pillars"]]
    scores = {p[0]: {"score": 10}, p[1]: {"score": 5}, p[2]: {"score": 2, "rationale": "Weak references"}}
    out = as_admin.put(f"/api/v1/rfps/{rid}/scorecard", json={"version": 0, "scores": scores, "decision": "bid"}).json()
    # Criterion 0: mean(100 %, 50 %) = 75 %; criterion 1: only one pillar scored, 20 %; total = (60*75 + 40*20) / 100.
    assert out["criterionTotals"] == {c0["id"]: 75.0, c1["id"]: 20.0}
    assert out["total"] == 53.0 and not out["complete"] and out["decision"] == "bid" and out["version"] == 1
    stale = as_admin.put(f"/api/v1/rfps/{rid}/scorecard", json={"version": 0, "scores": {}, "decision": "bid"})
    assert stale.status_code == 412
    over = as_admin.put(f"/api/v1/rfps/{rid}/scorecard", json={"version": 1, "scores": {p[0]: {"score": 11}}})
    assert over.status_code == 400 and over.json()["code"] == "score_out_of_range"
    # New criteria: the scorecard keeps its version until someone switches.
    as_admin.put("/api/v1/eval-criteria?domain=DES", json=_criteria([100], pillars=1))
    again = as_admin.get(f"/api/v1/rfps/{rid}/scorecard").json()
    assert again["newerCriteria"] and again["total"] == 53.0
    switched = as_admin.put(f"/api/v1/rfps/{rid}/scorecard", json={"version": 1, "scores": scores, "decision": "bid",
                                                                   "useCurrentCriteria": True}).json()  # fmt: skip
    assert not switched["newerCriteria"] and switched["total"] is None  # old pillars dropped
    as_admin.put(f"/api/v1/rfps/{rid}/members", json={"userId": str(seeded.member.id), "role": "contributor"})
    member = user_client(app, seeded.member.email)
    assert member.get(f"/api/v1/rfps/{rid}/scorecard").json()["canEdit"] is False
    r = member.put(f"/api/v1/rfps/{rid}/scorecard", json={"version": 2, "scores": {}, "decision": "no_bid"})
    assert r.status_code in (403, 404)


def test_ai_suggestion_fills_only_unscored_pillars(as_admin: TestClient, bid_gw: BidFitGateway) -> None:
    rid = create_rfp(as_admin, types=["DES-TMS"])["rfp"]["id"]
    sc = as_admin.get(f"/api/v1/rfps/{rid}/scorecard").json()
    first = sc["criteria"]["criteria"][0]["pillars"][0]["id"]
    as_admin.put(f"/api/v1/rfps/{rid}/scorecard", json={"version": 0, "scores": {first: {"score": 2}}})
    out = as_admin.post(f"/api/v1/rfps/{rid}/scorecard/suggest").json()
    assert out["scores"][first] == {"score": 2, "rationale": None, "source": "human"}  # people are never overwritten
    ai = [v for k, v in out["scores"].items() if k != first]
    assert ai and all(v["score"] == 7 and v["source"] == "ai" for v in ai)
    assert out["complete"] and out["aiModel"] == "mock/claude-haiku-5-5"
    call = next(r for r in bid_gw.requests if r.get("skill") == "bid-fit")
    assert call["tier"] == "standard" and {d["label"] for d in call["documents"]} == {"CRITERIA", "RFP"}


# ---------------------------------------------------------------------------------------------- outcomes & analytics


def _submitted(db: Session, rid: str) -> None:
    r = db.get(Rfp, uuid.UUID(rid))
    assert r is not None
    r.status, r.submitted_at = "submitted", datetime.now(UTC)
    db.commit()


def test_outcome_details_win_loss_and_library_tag(app, as_admin: TestClient, seeded: Seeded, db: Session) -> None:  # type: ignore[no-untyped-def]
    outcomes = [("won", None, "Rival A", "similar"), ("lost", "price", "Rival B", "higher"),
                ("lost", "technical_fit", "Rival B", "similar"), ("no_decision", None, None, None)]  # fmt: skip
    ids = []
    for i, (outcome, code, comp, price) in enumerate(outcomes):
        created = create_rfp(as_admin, types=["DES-TMS"], title=f"Fictional tender {i}", customer="Fictional Port")
        rid = created["rfp"]["id"]
        ids.append(rid)
        _submitted(db, rid)
        body = {"outcome": outcome, "reason": "notes", "reasonCode": code, "competitor": comp, "pricePosition": price}
        r = as_admin.patch(f"/api/v1/rfps/{rid}/outcome", json=body)
        assert r.status_code == 200, r.text
    detail = as_admin.get(f"/api/v1/rfps/{ids[1]}").json()
    assert (detail["outcomeReasonCode"], detail["outcomeCompetitor"], detail["outcomePricePosition"]) == (
        "price", "Rival B", "higher")  # fmt: skip
    wl = as_admin.get("/api/v1/analytics/win-loss?days=30").json()
    assert (wl["totals"]["won"], wl["totals"]["lost"], wl["totals"]["noDecision"]) == (1, 2, 1)
    assert wl["totals"]["winRate"] == round(1 / 3, 3)  # no decision is excluded from the rate
    assert {c["key"]: c["value"] for c in wl["lossReasons"]} == {"price": 1, "technical_fit": 1}
    assert next(b for b in wl["byCompetitor"] if b["key"] == "Rival B")["lost"] == 2
    assert wl["byProposalType"][0]["key"] == "DES-TMS" and len(wl["recent"]) == 4
    manager = user_client(app, seeded.manager.email)  # RSBM only: sees no DES outcome
    assert manager.get("/api/v1/analytics/win-loss").json()["totals"]["won"] == 0
    member = user_client(app, seeded.member.email)  # no view_analytics
    assert member.get("/api/v1/analytics/win-loss").status_code == 403

    # An item published from the won RFP carries the outcome tag.
    item = LibraryItem(tenant_id=seeded.tenant_id, business_domain_id=seeded.des_id, name="Published answer",
                       kind="answer", source="rfp_publish", body_text="x", source_rfp_id=uuid.UUID(ids[0]),
                       created_by=seeded.admin.id)  # fmt: skip
    db.add(item)
    db.commit()
    as_admin.patch(f"/api/v1/rfps/{ids[0]}/outcome", json={"outcome": "won"})
    tag = db.execute(
        select(TagValue.value).join(LibraryItemTag, LibraryItemTag.tag_value_id == TagValue.id)
        .where(LibraryItemTag.item_id == item.id)
    ).scalars().all()  # fmt: skip
    assert tag == ["Won"]


def test_usage_figures_come_from_records(app, as_admin: TestClient, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    rid = create_rfp(as_admin, types=["DES-TMS"])["rfp"]["id"]
    sid = as_admin.post(f"/api/v1/rfps/{rid}/sections", json={"name": "A", "requirementText": "Shall A."}).json()["id"]
    as_admin.post(f"/api/v1/sections/{sid}/responses", json={"body": "Answer A."})
    as_admin.post(f"/api/v1/sections/{sid}/submit")
    as_admin.post(f"/api/v1/sections/{sid}/request-changes", json={"comment": "More detail"})
    as_admin.post(f"/api/v1/sections/{sid}/responses", json={"body": "Answer A, detailed."})
    as_admin.post(f"/api/v1/sections/{sid}/submit")
    as_admin.post(f"/api/v1/sections/{sid}/approve", json={})
    u = as_admin.get("/api/v1/analytics/usage?days=7&domain=DES").json()
    assert u["rfpsCreated"] == 1 and u["answersWritten"] == 2 and u["approvals"] == 1 and u["sendBacks"] == 1
    assert {c["key"]: c["value"] for c in u["answersByOrigin"]} == {"human": 2}
    assert u["avgHoursInReview"] is not None and u["libraryReuseRate"] == 0.0
    assert u["topContributors"][0] == {"key": "Ada Admin", "value": 2}
    assert as_admin.get("/api/v1/analytics/usage?domain=XX").status_code == 404
    assert user_client(app, seeded.member.email).get("/api/v1/analytics/usage").status_code == 403


def test_review_roll_up_lets_an_approved_rfp_be_submitted(as_admin: TestClient) -> None:
    rid = create_rfp(as_admin, types=["DES-TMS"])["rfp"]["id"]
    status = lambda: as_admin.get(f"/api/v1/rfps/{rid}").json()["status"]  # noqa: E731
    a, b = (
        as_admin.post(f"/api/v1/rfps/{rid}/sections", json={"name": n, "requirementText": f"Shall {n}."}).json()["id"]
        for n in ("A", "B")
    )
    as_admin.post(f"/api/v1/sections/{a}/responses", json={"body": "Answer A."})
    as_admin.post(f"/api/v1/sections/{a}/submit")
    assert status() == "in_review"
    as_admin.post(f"/api/v1/sections/{a}/approve", json={})
    assert status() == "in_progress"  # B still has no answer
    as_admin.post(f"/api/v1/sections/{b}/responses", json={"body": "Answer B."})
    as_admin.post(f"/api/v1/sections/{b}/approve", json={})
    assert status() == "approved"
    as_admin.post(f"/api/v1/sections/{a}/responses", json={"body": "Answer A, reworked."})
    assert status() == "in_progress"  # a reworked answer reopens review
    as_admin.post(f"/api/v1/sections/{a}/approve", json={})
    assert status() == "approved"
    r = as_admin.post(f"/api/v1/rfps/{rid}/transition", json={"to": "submitted"})
    assert r.status_code == 200 and r.json()["status"] == "submitted"
    as_admin.post(f"/api/v1/sections/{a}/request-changes", json={"comment": "Late change"})
    assert status() == "submitted"  # never moved out of submitted by the roll-up


def test_review_during_extraction_is_rolled_up_when_extraction_ends(as_admin: TestClient, db: Session) -> None:
    """Phase 11 defect: approvals made while extraction ran left the RFP "extracted" instead of "approved"."""
    import uuid as _uuid

    from yrfp.ai.client import get_ai_client
    from yrfp.core.config import get_settings
    from yrfp.models import Rfp
    from yrfp.requirements.extraction import run_extraction

    rid = create_rfp(as_admin, types=["DES-TMS"])["rfp"]["id"]
    sid = as_admin.post(f"/api/v1/rfps/{rid}/sections", json={"name": "A", "requirementText": "Shall A."}).json()["id"]
    rfp = db.get(Rfp, _uuid.UUID(rid))
    assert rfp is not None
    rfp.status = "extracting"  # an extraction is running
    db.commit()
    as_admin.post(f"/api/v1/sections/{sid}/responses", json={"body": "Answer A."})
    as_admin.post(f"/api/v1/sections/{sid}/approve", json={})
    assert as_admin.get(f"/api/v1/rfps/{rid}").json()["status"] == "extracting"  # roll-up waits for extraction
    settings = get_settings()
    run_extraction(db, settings, get_ai_client(settings), _uuid.UUID(rid), None)
    assert as_admin.get(f"/api/v1/rfps/{rid}").json()["status"] == "approved"
