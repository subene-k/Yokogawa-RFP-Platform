"""Phase 3: AI summary, explainers and metering - through the real gateway client against a simulated gateway."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.conftest import Seeded, login
from tests.factories import create_rfp, text_pdf
from yrfp.ai.client import GatewayClient, set_ai_client
from yrfp.core.config import get_settings
from yrfp.models import AiCall, AuditEvent, Rfp, RfpSummary
from yrfp.summary.service import parse_date

SPEC = text_pdf(
    [
        "Tender T-001 Fictional Port Authority\nTerminal automation system replacement\nContact: buyer@port.example",
        "Submission deadline: 15 January 2027, 12:00\nBidders shall hold ISO 9001 certification.",
        "Section 5 Technical\nThe system shall be fault tolerant.",
    ]
)

SUMMARY_DATA: dict[str, Any] = {
    "executiveSummary": {
        "text": "Replacement terminal automation system for a fictional port.",
        "citations": [{"file": "F1", "page": 1}, {"file": "F9", "page": 1}],
    },
    "solicitation": {
        "rfpNumber": {"value": "T-001", "citations": [{"file": "F1", "page": 1}]},
        "issuer": {"value": "Fictional Port Authority", "citations": [{"file": "F1", "page": 1}]},
        "contact": {"value": "buyer@port.example", "citations": [{"file": "F1", "page": 1}]},
        "tenderType": {"value": "Tender", "citations": []},
        "vertical": {"value": None, "citations": []},
        "estimatedValue": {"value": "Not stated", "citations": []},
        "submissionDeadline": {"value": "15 January 2027, 12:00", "citations": [{"file": "F1", "page": 2}]},
        "evaluationMethod": {"value": None, "citations": []},
        "periodOfPerformance": {"value": None, "citations": []},
    },
    "complianceRequirements": [{"text": "ISO 9001 certification", "citations": [{"file": "F1", "page": 999}]}],
    "keyDates": [{"label": "Submission", "dateText": "15 January 2027", "citations": [{"file": "F1", "page": 2}]}],
    "highlights": [
        {
            "section": "5 Technical",
            "bullets": [
                {"text": "Fault tolerant system", "type": "mandatory", "citations": [{"file": "F1", "page": 3}]}
            ],
        },
        {"section": "Empty", "bullets": []},
    ],
}


class FakeGateway:
    """Stands in for the AI Gateway service; records the requests it receives."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.fail_with: tuple[int, dict[str, Any]] | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append({**body, "auth": request.headers.get("authorization")})
        if self.fail_with:
            return httpx.Response(self.fail_with[0], json=self.fail_with[1])
        data = (
            {"explainer": "Fictional scope of work issued by the port authority."}
            if body["skill"] == "file-explainer"
            else SUMMARY_DATA
        )
        return httpx.Response(
            200,
            json={
                "requestId": "gw-1",
                "provider": "mock",
                "model": "claude-opus-5-5",
                "stopReason": "end_turn",
                "text": json.dumps(data),
                "data": data,
                "usage": {
                    "inputTokens": 1200,
                    "outputTokens": 300,
                    "cacheReadTokens": 0,
                    "cacheWriteTokens": 0,
                    "costUsd": 0.0108,
                },
                "redactions": 1,
                "injectionFlags": [],
                "latencyMs": 42,
            },
        )


@pytest.fixture
def gateway(monkeypatch) -> Iterator[FakeGateway]:  # type: ignore[no-untyped-def]
    settings = get_settings()
    monkeypatch.setattr(settings, "ai_enabled", True)
    monkeypatch.setattr(settings, "gateway_service_token", SecretStr("s" * 40))
    fake = FakeGateway()
    set_ai_client(
        GatewayClient(
            settings, http=httpx.Client(base_url="http://gateway.test", transport=httpx.MockTransport(fake.handler))
        )
    )
    yield fake
    set_ai_client(None)


def test_upload_produces_summary_explainer_and_metering(
    as_admin: TestClient, gateway: FakeGateway, db: Session
) -> None:
    rfp = create_rfp(as_admin, files=[("Spec.pdf", SPEC)])["rfp"]
    s = as_admin.get(f"/api/v1/rfps/{rfp['id']}/summary").json()
    assert s["status"] == "ready" and s["aiEnabled"] is True and s["model"] == "claude-opus-5-5"
    d = s["data"]
    # Citations to pages that were never supplied are dropped and counted (F9 p.1 and F1 p.999).
    assert d["executiveSummary"]["citations"] == [
        {"fileId": rfp["files"][0]["id"], "filename": "Spec.pdf", "label": "F1", "page": 1}
    ]
    assert d["complianceRequirements"][0]["citations"] == [] and s["droppedCitations"] == 2
    # Missing / "Not stated" values become null (rendered as "Not stated"), never invented.
    assert d["solicitation"]["vertical"]["value"] is None and d["solicitation"]["estimatedValue"]["value"] is None
    assert d["solicitation"]["contact"]["value"] == "buyer@port.example"
    assert d["solicitation"]["submissionDeadline"]["dateIso"] == "2027-01-15"
    assert d["keyDates"][0]["dateIso"] == "2027-01-15"
    assert [h["section"] for h in d["highlights"]] == ["5 Technical"]  # empty sections removed

    # Due date filled from the summary because none was set.
    db.expire_all()
    assert db.get(Rfp, rfp["id"]).due_at.date().isoformat() == "2027-01-15"  # type: ignore[union-attr]

    # Explainer drafted by AI and shown as unconfirmed.
    f = as_admin.get(f"/api/v1/rfps/{rfp['id']}").json()["files"][0]
    assert f["explainer"].startswith("Fictional scope") and f["explainerSource"] == "ai" and not f["explainerConfirmed"]

    # What was sent to the gateway: labelled pages, domain, PII restore, service token; no other domain data.
    summary_req = next(r for r in gateway.requests if r["skill"] == "rfp-summary")
    assert summary_req["businessDomain"] == "DES" and summary_req["tier"] == "heavy" and summary_req["restorePii"]
    assert summary_req["documents"][0]["label"] == "F1" and "[[F1 p.2]]" in summary_req["documents"][0]["text"]
    assert summary_req["auth"] == "Bearer " + "s" * 40 and summary_req["jsonSchema"]["type"] == "object"

    # Every AI call is metered without content.
    calls = db.execute(select(AiCall).order_by(AiCall.created_at)).scalars().all()
    # Phase 4: the first upload also extracts requirements automatically (third call).
    assert [c.skill for c in calls] == ["file-explainer", "rfp-summary", "extract-rfp-requirements"]
    assert calls[1].input_tokens == 1200 and float(calls[1].cost_usd) == 0.0108 and calls[1].status == "ok"
    actions = set(db.execute(select(AuditEvent.action)).scalars())
    assert {"rfp.summary_generated", "rfp.due_from_summary"} <= actions


def test_existing_due_date_is_not_overwritten(as_admin: TestClient, gateway: FakeGateway, db: Session) -> None:
    rfp = create_rfp(as_admin, files=[("Spec.pdf", SPEC)], dueAt="2027-02-01T10:00:00+00:00")["rfp"]
    db.expire_all()
    assert db.get(Rfp, rfp["id"]).due_at.date().isoformat() == "2027-02-01"  # type: ignore[union-attr]


def test_refresh_summary_permissions_and_errors(
    app,
    as_admin: TestClient,
    gateway: FakeGateway,
    seeded: Seeded,  # type: ignore[no-untyped-def]
    db: Session,
) -> None:
    rfp = create_rfp(as_admin, files=[("Spec.pdf", SPEC)])["rfp"]
    url = f"/api/v1/rfps/{rfp['id']}/summary/refresh"
    r = as_admin.post(url)
    assert r.status_code == 202 and as_admin.get(f"/api/v1/rfps/{rfp['id']}/summary").json()["status"] == "ready"

    gateway.fail_with = (422, {"code": "provider_refusal", "detail": "The model declined this request."})
    as_admin.post(url)
    s = as_admin.get(f"/api/v1/rfps/{rfp['id']}/summary").json()
    assert s["status"] == "failed" and "declined" in s["error"]
    failed = db.execute(select(AiCall).where(AiCall.status == "error")).scalars().all()
    assert failed and failed[-1].error_code == "provider_refusal"

    as_admin.put(f"/api/v1/rfps/{rfp['id']}/members", json={"userId": str(seeded.member.id), "role": "contributor"})
    with TestClient(app, headers={"X-Requested-With": "yrfp"}) as member:
        login(member, seeded.member.email)
        assert member.post(url).json()["code"] == "not_rfp_manager"
        assert member.get(f"/api/v1/rfps/{rfp['id']}/summary").status_code == 200

    empty = create_rfp(as_admin)["rfp"]
    assert as_admin.post(f"/api/v1/rfps/{empty['id']}/summary/refresh").json()["code"] == "nothing_to_summarise"


def test_gateway_without_provider_marks_summary_failed(as_admin: TestClient, gateway: FakeGateway) -> None:
    gateway.fail_with = (503, {"code": "provider_not_configured", "detail": "No AI provider is configured."})
    rfp = create_rfp(as_admin, files=[("Spec.pdf", SPEC)])["rfp"]
    s = as_admin.get(f"/api/v1/rfps/{rfp['id']}/summary").json()
    assert s["status"] in ("failed", "none")
    r = as_admin.post(f"/api/v1/rfps/{rfp['id']}/summary/refresh")
    assert r.status_code == 202
    assert as_admin.get(f"/api/v1/rfps/{rfp['id']}/summary").json()["status"] == "failed"


def test_ai_disabled(as_admin: TestClient) -> None:
    rfp = create_rfp(as_admin, files=[("Spec.pdf", SPEC)])["rfp"]
    assert as_admin.post(f"/api/v1/rfps/{rfp['id']}/summary/refresh").json()["code"] == "ai_disabled"


def test_explainer_confirm_edit_and_suggest(as_admin: TestClient, gateway: FakeGateway) -> None:
    rfp = create_rfp(as_admin, files=[("Spec.pdf", SPEC)])["rfp"]
    fid = rfp["files"][0]["id"]
    base = f"/api/v1/rfps/{rfp['id']}/files/{fid}"
    confirmed = as_admin.patch(base, json={"confirmExplainer": True}).json()
    assert confirmed["explainerConfirmed"] is True and confirmed["explainerSource"] == "ai"
    edited = as_admin.patch(base, json={"explainer": "Main specification (edited)."}).json()
    assert edited["explainer"] == "Main specification (edited)." and edited["explainerSource"] == "human"
    suggested = as_admin.post(f"{base}/explainer/suggest").json()
    assert suggested["explainerSource"] == "ai" and suggested["explainer"].startswith("Fictional")


def test_ai_call_log_is_append_only(as_admin: TestClient, gateway: FakeGateway, db: Session) -> None:
    create_rfp(as_admin, files=[("Spec.pdf", SPEC)])
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("UPDATE ai_calls SET cost_usd = 0"))
    db.rollback()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2027-01-15", "2027-01-15"),
        ("15 January 2027, 12:00 GST", "2027-01-15"),
        ("Closing on January 15th, 2027", "2027-01-15"),
        ("05/06/2027", None),  # ambiguous day/month: never guessed
        ("within 4 weeks of award", None),
        (None, None),
    ],
)
def test_parse_date(raw: str | None, expected: str | None) -> None:
    assert parse_date(raw) == expected


def test_summary_row_relationship(as_admin: TestClient, gateway: FakeGateway, db: Session) -> None:
    rfp = create_rfp(as_admin, files=[("Spec.pdf", SPEC)])["rfp"]
    row = db.get(RfpSummary, rfp["id"])
    assert row is not None and row.version == 1 and row.source_files[0]["filename"] == "Spec.pdf"


def _walk(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def test_summary_schema_stays_within_anthropic_grammar_limits() -> None:
    """Live check 1 Dec 2026: nested citation objects + nullable unions gave 'compiled grammar is too large'."""
    from yrfp.summary.service import SUMMARY_SCHEMA

    nodes = list(_walk(SUMMARY_SCHEMA))
    assert not [n for n in nodes if isinstance(n.get("type"), list) or "anyOf" in n]  # no union types
    objects = [n for n in nodes if n.get("type") == "object"]
    assert all(set(n["required"]) == set(n["properties"]) for n in objects)  # no optional parameters
    citation_arrays = [n["properties"]["citations"] for n in objects if "citations" in n["properties"]]
    assert citation_arrays and all(c["items"] == {"type": "string"} for c in citation_arrays)


def test_string_page_markers_are_parsed_and_verified() -> None:
    from yrfp.summary.service import Corpus, postprocess

    corpus = Corpus(
        documents=[], files=[{"label": "F1", "fileId": "f-1", "filename": "Spec.pdf", "pages": 3}], truncated=False
    )
    raw = {
        "executiveSummary": {
            "text": "Scope.",
            "citations": ["F1 p.2", "[[F1 p.3]]", "f1 p.2", "F2 p.1", "F1 p.9", "x"],
        },
        "solicitation": {"rfpNumber": {"value": "Not stated", "citations": ["F1 p.1"]}},
    }
    data, dropped = postprocess(raw, corpus)
    assert [c["page"] for c in data["executiveSummary"]["citations"]] == [2, 3]  # duplicates merged
    assert dropped == 3  # unknown file, page out of range, unparseable marker
    assert data["solicitation"]["rfpNumber"] == {"value": None, "citations": []}


def test_near_empty_document_gets_no_ai_call(as_admin: TestClient, gateway: FakeGateway, db: Session) -> None:
    """Phase 11 guard: a PDF with only a few characters is neither summarised nor explained by the model."""
    rfp = create_rfp(as_admin, files=[("blank.pdf", text_pdf(["F1", ""]))])["rfp"]
    s = as_admin.get(f"/api/v1/rfps/{rfp['id']}/summary").json()
    assert s["status"] == "failed" and s["data"] is None
    skills = [r.get("skill") for r in gateway.requests]
    assert "rfp-summary" not in skills and "file-explainer" not in skills
    f = as_admin.get(f"/api/v1/rfps/{rfp['id']}").json()["files"][0]
    assert f["explainer"] is None
    r = as_admin.post(f"/api/v1/rfps/{rfp['id']}/files/{f['id']}/explainer/suggest")
    assert r.status_code == 409 and r.json()["code"] == "insufficient_text"
    assert not [c.skill for c in db.execute(select(AiCall)).scalars().all() if c.skill != "embed"]
