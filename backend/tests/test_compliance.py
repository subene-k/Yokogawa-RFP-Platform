"""Phase 6: evidence links, compliance assessment (gated, advisory, code rules), deterministic score, customer-facing
statements with human verification, vocabularies and mapping, matrix export. Fictional content only."""

from __future__ import annotations

import io
import json
import re
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import Seeded, _make_user
from tests.factories import create_rfp, text_pdf
from tests.test_library import FakeGateway, upload, user_client
from yrfp.ai.client import GatewayClient, set_ai_client
from yrfp.compliance.schemas import ComplianceRowOut, RowCapabilities, VerdictOut
from yrfp.compliance.service import compute_stats
from yrfp.core.config import get_settings
from yrfp.models import AuditEvent, ComplianceVerdict


class ComplianceGateway(FakeGateway):
    """Adds the assess-compliance skill: decides by keywords in the answer, like the gateway's mock provider."""

    def __init__(self) -> None:
        super().__init__()
        self.fail_compliance = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path != "/v1/complete" or body.get("skill") != "assess-compliance":
            return super().handler(request)
        self.requests.append({**body, "path": request.url.path})
        if self.fail_compliance:
            return httpx.Response(502, json={"code": "provider_error", "detail": "AI provider error (500)."})
        doc = next(d["text"] for d in body["documents"] if d["label"] == "REQ")
        codes = body["jsonSchema"]["properties"]["items"]["items"]["properties"]["code"]["enum"]
        items = []
        for ref, block in re.findall(r"\[\[(R\d+)\]\][^\n]*\n(.*?)(?=\n\[\[R\d+\]\]|\Z)", doc, re.DOTALL):
            answer = block.split("Answer:", 1)[1].split("Linked evidence:", 1)[0].lower()
            if "deviat" in answer:
                st, risk, code = "non_compliant", "high", "V" if "V" in codes else codes[-1]
            elif "partly" in answer:
                st, risk, code = "partially_compliant", "medium", "CC" if "CC" in codes else codes[0]
            else:
                st, risk, code = "fully_compliant", "low", codes[0]
            items.append(
                {
                    "ref": ref,
                    "status": st,
                    "risk": risk,
                    "reason": f"{st} reason",
                    "suggestedFix": "",
                    "code": code,
                    "remark": '=HYPERLINK("x")' if st == "non_compliant" else "",
                }
            )
        data = {"items": items}
        return httpx.Response(
            200,
            json={
                "requestId": "g",
                "provider": "mock",
                "model": "mock/claude-opus-5-5",
                "tier": "heavy",
                "stopReason": "end_turn",
                "text": json.dumps(data),
                "data": data,
                "usage": {"inputTokens": 10, "outputTokens": 5, "costUsd": 0.0},
                "redactions": 0,
                "injectionFlags": [],
                "latencyMs": 1,
            },
        )


@pytest.fixture
def cgw(monkeypatch) -> Iterator[ComplianceGateway]:  # type: ignore[no-untyped-def]
    settings = get_settings()
    monkeypatch.setattr(settings, "ai_enabled", True)
    monkeypatch.setattr(settings, "gateway_service_token", SecretStr("s" * 40))
    fake = ComplianceGateway()
    set_ai_client(
        GatewayClient(
            settings, http=httpx.Client(base_url="http://gw.test", transport=httpx.MockTransport(fake.handler))
        )
    )
    yield fake
    set_ai_client(None)


def _section(client: TestClient, rid: str, name: str, text: str, **kw: Any) -> str:
    r = client.post(f"/api/v1/rfps/{rid}/sections", json={"name": name, "requirementText": text, **kw})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _answer(client: TestClient, sid: str, body: str) -> None:
    r = client.post(f"/api/v1/sections/{sid}/responses", json={"body": body})
    assert r.status_code == 201, r.text


def _tender(client: TestClient) -> tuple[str, dict[str, str]]:
    rid = create_rfp(client, types=["DES-TMS"])["rfp"]["id"]
    ids = {
        "sil": _section(client, rid, "Overfill protection", "Overfill protection shall be SIL 2 per IEC 61511."),
        "lang": _section(client, rid, "Operator language", "Operator screens shall support Arabic."),
        "brand": _section(client, rid, "Brand", "The PLC shall be brand X."),
    }
    _section(client, rid, "Submission", "Submit two copies.", nodeRole="instruction")  # not a compliance row
    return rid, ids


def _overview(client: TestClient, rid: str) -> dict[str, Any]:
    r = client.get(f"/api/v1/rfps/{rid}/compliance")
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def _row(ov: dict[str, Any], sid: str) -> dict[str, Any]:
    return next(r for r in ov["rows"] if r["sectionId"] == sid)


# ---------------------------------------------------------------------------------------------- score (pure)


def _r(status: str | None, risk: str = "low", skipped: bool = False, **kw: Any) -> ComplianceRowOut:
    from datetime import UTC, datetime

    verdict = (
        VerdictOut(
            ai_status=status,
            risk=risk,
            reason="",
            suggested_fix="",
            suggested_code=None,  # type: ignore[arg-type]
            suggested_remark=None,
            downgraded=False,
            model=None,
            assessed_at=datetime.now(UTC),
            stale=kw.pop("stale", False),
        )
        if status
        else None
    )
    return ComplianceRowOut(
        section_id="x",
        path="1",
        number=None,
        name="n",
        requirement_text="t",
        required_level="mandatory",
        section_type="other",
        has_response=True,
        response_version=1,
        response_excerpt="a",
        verdict=verdict,
        skipped=skipped,
        code=kw.pop("code", None),
        code_label=None,
        canonical=None,
        remark=None,
        impact=None,
        code_source=None,
        set_by=None,
        set_at=None,
        verification=kw.pop("verification", "pending_verification"),
        verified_by=None,
        verified_at=None,
        verification_comment=None,
        changed_since_verification=False,
        evidence_required=kw.pop("evidence_required", False),
        evidence_count=kw.pop("evidence_count", 0),
        capabilities=RowCapabilities(can_edit=False, can_verify=False, can_skip=False, can_assess=False),
    )


def test_score_matches_hand_calculation() -> None:
    """(fully + 0.5 * partially) / (fully + partially + non + missing) * 100; manual, n/a, skipped and unassessed
    rows are left out of the score but counted separately."""
    rows = [
        *[_r("fully_compliant") for _ in range(5)],
        *[_r("partially_compliant", "medium") for _ in range(2)],
        _r("non_compliant", "high"),
        _r("missing", "high"),
        _r("requires_manual_check", "medium"),
        _r("not_applicable"),
        _r(None),
        _r("non_compliant", "high", skipped=True),
        _r("fully_compliant", stale=True, code="C", verification="verified"),
        _r("fully_compliant", code="V", evidence_required=True),
    ]
    st = compute_stats(rows)
    # fully 7, partially 2, non 1, missing 1 -> assessable 11 -> (7 + 1) / 11 * 100 = 72.7
    assert (st.fully, st.partially, st.non_compliant, st.missing, st.assessable) == (7, 2, 1, 1, 11)
    assert st.score == round(8 / 11 * 100, 1) == 72.7
    assert (st.manual, st.not_applicable, st.not_assessed, st.skipped, st.total) == (1, 1, 1, 1, 15)
    assert (st.high_risk, st.stale, st.with_code, st.verified, st.pending_verification) == (2, 1, 2, 1, 1)
    assert st.missing_evidence == 1 and st.codes == {"C": 1, "V": 1}
    assert compute_stats([_r("requires_manual_check")]).score is None  # nothing assessable -> no score


# ---------------------------------------------------------------------------------------------- vocabularies


def test_house_vocabularies_are_seeded_and_mapped(as_admin: TestClient) -> None:
    vocabs = {v["name"]: v for v in as_admin.get("/api/v1/compliance/vocabularies").json()}
    des = vocabs["YEA Table of Compliance (DES)"]
    assert des["domainCode"] == "DES" and des["isDefault"] and des["isSystem"]
    mapping = {c["code"]: c["canonical"] for c in des["codes"]}
    assert mapping == {
        "C": "comply",
        "CC": "comply_with_clarification",
        "N": "comply_with_clarification",
        "E": "enhancement",
        "A": "alternative",
        "V": "deviation",
        "na": "not_applicable",
    }
    assert {c["code"] for c in vocabs["YEA Table of Compliance (RSBM)"]["codes"]} == {"C", "N", "E", "A", "V"}


def test_vocabulary_admin(as_admin: TestClient, app, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    bad = as_admin.post(
        "/api/v1/compliance/vocabularies", json={"name": "X", "codes": [{"code": "Q", "canonical": "maybe"}]}
    )
    assert bad.status_code == 400 and bad.json()["code"] == "invalid_vocabulary"
    dup = as_admin.post(
        "/api/v1/compliance/vocabularies",
        json={"name": "X", "codes": [{"code": "A", "canonical": "comply"}, {"code": "A", "canonical": "deviation"}]},
    )
    assert dup.status_code == 400
    modec = as_admin.post(
        "/api/v1/compliance/vocabularies",
        json={
            "name": "MODEC workbook",
            "domain": "DES",
            "isDefault": True,
            "codes": [
                {"code": "IC", "label": "In Compliance", "canonical": "comply"},
                {"code": "DEV", "label": "Deviation", "canonical": "deviation"},
                {"code": "NA", "label": "Not Applicable", "canonical": "not_applicable"},
            ],
        },
    )
    assert modec.status_code == 201 and modec.json()["isDefault"]
    vocabs = {v["name"]: v for v in as_admin.get("/api/v1/compliance/vocabularies").json()}
    assert not vocabs["YEA Table of Compliance (DES)"]["isDefault"]  # one default per domain
    member = user_client(app, seeded.member.email)
    assert (
        member.post(
            "/api/v1/compliance/vocabularies", json={"name": "Y", "codes": [{"code": "C", "canonical": "comply"}]}
        ).status_code
        == 403
    )
    assert member.get("/api/v1/compliance/vocabularies").status_code == 200


# ---------------------------------------------------------------------------------------------- assessment


def test_gate_assessment_rules_score_and_stale(as_admin: TestClient, cgw: ComplianceGateway, db: Session) -> None:
    rid, ids = _tender(as_admin)
    ov = _overview(as_admin, rid)
    assert len(ov["rows"]) == 3  # the instruction is not a compliance row
    assert ov["gate"] == {"ready": False, "unanswered": 3} and ov["canRun"]
    assert ov["vocabulary"]["name"] == "YEA Table of Compliance (DES)"

    # Gated until every requirement has an answer; an admin may override with a reason (audited).
    r = as_admin.post(f"/api/v1/rfps/{rid}/compliance/assess", json={})
    assert r.status_code == 409 and r.json()["code"] == "compliance_gated" and r.json()["unanswered"] == 3
    r = as_admin.post(f"/api/v1/rfps/{rid}/compliance/assess", json={"overrideReason": "Early check for kick-off"})
    assert r.status_code == 202 and r.json()["status"] == "done" and r.json()["done"] == 3
    ov = _overview(as_admin, rid)
    assert {x["verdict"]["aiStatus"] for x in ov["rows"]} == {"missing"}
    assert not [q for q in cgw.requests if q.get("skill") == "assess-compliance"]  # no AI call for empty answers
    assert db.execute(select(AuditEvent).where(AuditEvent.action == "compliance.assessment_started")).scalars().first()

    # Answer everything. "sil" has linked library evidence; "lang" is mandatory with nothing behind it.
    item = upload(
        as_admin, [("TMS.pdf", text_pdf(["Overfill protection certified SIL 2 per IEC 61511."]))], approve=True
    )
    assert (
        as_admin.post(
            f"/api/v1/sections/{ids['sil']}/evidence/library", json={"libraryItemId": item["items"][0]["id"]}
        ).status_code
        == 201
    )
    _answer(as_admin, ids["sil"], "Our overfill protection is certified SIL 2 per IEC 61511.")
    _answer(as_admin, ids["lang"], "Operator screens are available in Arabic.")
    _answer(as_admin, ids["brand"], "We propose a deviation: brand Y with equivalent function.")
    assert _overview(as_admin, rid)["gate"] == {"ready": True, "unanswered": 0}
    r = as_admin.post(f"/api/v1/rfps/{rid}/compliance/assess", json={})
    assert r.status_code == 202 and r.json()["status"] == "done" and r.json()["failed"] == 0
    calls = [q for q in cgw.requests if q.get("skill") == "assess-compliance"]
    assert len(calls) == 1 and calls[0]["tier"] == "heavy"  # one batch, heavy tier (D-040)
    assert calls[0]["jsonSchema"]["properties"]["items"]["items"]["properties"]["code"]["enum"][0] == "C"
    ov = _overview(as_admin, rid)
    sil, lang, brand = (_row(ov, ids[k]) for k in ("sil", "lang", "brand"))
    assert sil["verdict"]["aiStatus"] == "fully_compliant" and not sil["verdict"]["downgraded"]
    # Unsupported mandatory claim is never "fully compliant" (code rule, whatever the model says).
    assert lang["verdict"]["aiStatus"] == "requires_manual_check" and lang["verdict"]["downgraded"]
    assert lang["verdict"]["reason"].startswith("No supporting evidence") and lang["verdict"]["risk"] == "medium"
    assert brand["verdict"]["aiStatus"] == "non_compliant" and brand["verdict"]["suggestedCode"] == "V"
    st = ov["stats"]
    assert (st["fully"], st["nonCompliant"], st["manual"], st["assessable"], st["score"]) == (1, 1, 1, 2, 50.0)
    assert st["highRisk"] == 1 and st["stale"] == 0

    # A changed answer makes the verdict stale (flagged, still counted until re-assessed).
    _answer(as_admin, ids["sil"], "Updated: SIL 2 certified overfill protection on every bay.")
    ov = _overview(as_admin, rid)
    assert _row(ov, ids["sil"])["verdict"]["stale"] and ov["stats"]["stale"] == 1
    r = as_admin.post(f"/api/v1/sections/{ids['sil']}/compliance/assess")
    assert r.status_code == 202 and r.json()["scope"] == "section"
    assert not _row(_overview(as_admin, rid), ids["sil"])["verdict"]["stale"]

    # Skipped rows are excluded from later runs and from the score.
    assert as_admin.patch(f"/api/v1/sections/{ids['brand']}/compliance", json={"skipped": True}).json()["skipped"]
    st = _overview(as_admin, rid)["stats"]
    assert st["skipped"] == 1 and st["score"] == 100.0 and st["nonCompliant"] == 0
    before = len(db.execute(select(ComplianceVerdict)).scalars().all())
    as_admin.post(f"/api/v1/rfps/{rid}/compliance/assess", json={})
    after = db.execute(select(ComplianceVerdict)).scalars().all()
    assert len(after) == before + 2  # sil and lang only


def test_failed_ai_batch_is_isolated(as_admin: TestClient, cgw: ComplianceGateway) -> None:
    rid, ids = _tender(as_admin)
    for sid in ids.values():
        _answer(as_admin, sid, "We comply.")
    cgw.fail_compliance = True
    run = as_admin.post(f"/api/v1/rfps/{rid}/compliance/assess", json={}).json()
    assert run["status"] == "done" and run["failed"] == 3 and "could not be assessed" in run["error"]
    assert all(r["verdict"] is None for r in _overview(as_admin, rid)["rows"])
    assert as_admin.post(f"/api/v1/rfps/{rid}/compliance/assess", json={}).status_code == 202  # not left "running"


# ---------------------------------------------------------------------------------------------- statements


def test_statement_verification_four_eyes_and_reset(
    app, as_admin: TestClient, cgw: ComplianceGateway, seeded: Seeded, db: Session
) -> None:  # type: ignore[no-untyped-def]
    rid, ids = _tender(as_admin)
    for sid in ids.values():
        _answer(as_admin, sid, "We comply fully.")
    as_admin.post(f"/api/v1/rfps/{rid}/compliance/assess", json={})
    sil = ids["sil"]
    bad = as_admin.patch(f"/api/v1/sections/{sil}/compliance", json={"code": "ZZ"})
    assert bad.status_code == 400 and bad.json()["code"] == "invalid_code"
    row = as_admin.patch(f"/api/v1/sections/{sil}/compliance", json={"acceptSuggestion": True}).json()
    assert row["code"] == "C" and row["codeSource"] == "ai" and row["canonical"] == "comply"
    assert row["verification"] == "pending_verification"
    # The person who set the code cannot verify it (and Admin has no verify permission by default).
    r = as_admin.post(f"/api/v1/sections/{sil}/compliance/verify", json={"decision": "verified"})
    assert r.status_code == 403 and r.json()["code"] == "self_verification"
    approver = user_client(app, seeded.approver.email)
    db.execute(select(AuditEvent)).first()
    # The approver is not in DES -> cannot even see the RFP.
    assert approver.get(f"/api/v1/rfps/{rid}/compliance").status_code == 404
    reviewer = _make_user(db, seeded.tenant_id, "rev@example.com", "Rhea Reviewer", "approver", [seeded.des_id])
    db.commit()
    rc = user_client(app, reviewer.email)
    assert rc.patch(f"/api/v1/sections/{sil}/compliance", json={"code": "V"}).status_code == 403  # cannot edit
    v = rc.post(f"/api/v1/sections/{sil}/compliance/verify", json={"decision": "verified", "comment": "Checked"})
    assert v.status_code == 200, v.text
    assert v.json()["verification"] == "verified" and v.json()["verifiedBy"]["displayName"] == "Rhea Reviewer"
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "compliance.verified")).scalars().one()
    assert ev.before == {"verification": "pending_verification", "code": "C"} and ev.after["verification"] == "verified"
    assert _overview(as_admin, rid)["stats"]["verified"] == 1
    # Editing the answer after verification -> pending again, flagged as changed.
    _answer(as_admin, sil, "We comply fully, with two weeks of training.")
    row = _row(_overview(as_admin, rid), sil)
    assert (
        row["verification"] == "pending_verification" and row["changedSinceVerification"] and row["verifiedBy"] is None
    )
    # Changing the statement also needs a fresh verification.
    rc.post(f"/api/v1/sections/{sil}/compliance/verify", json={"decision": "verified"})
    row = as_admin.patch(
        f"/api/v1/sections/{sil}/compliance", json={"code": "CC", "remark": "Training on site."}
    ).json()
    assert row["verification"] == "pending_verification" and row["remark"] == "Training on site."
    rej = rc.post(f"/api/v1/sections/{sil}/compliance/verify", json={"decision": "rejected", "comment": "Use C"})
    assert rej.json()["verification"] == "rejected" and _overview(as_admin, rid)["stats"]["rejected"] == 1


def test_row_permissions(app, as_admin: TestClient, cgw: ComplianceGateway, seeded: Seeded, db: Session) -> None:  # type: ignore[no-untyped-def]
    rid, ids = _tender(as_admin)
    member = user_client(app, seeded.member.email)  # DES team member, not on the RFP team
    assert member.get(f"/api/v1/rfps/{rid}/compliance").status_code in (403, 404)
    # As a contributor on one section: may set the statement there, but not run, skip or verify.
    r = as_admin.post(
        f"/api/v1/sections/{ids['sil']}/assignees", json={"userId": str(seeded.member.id), "role": "contributor"}
    )
    assert r.status_code == 200, r.text
    ov = _overview(member, rid)
    assert not ov["canRun"] and _row(ov, ids["sil"])["capabilities"]["canEdit"]
    assert not _row(ov, ids["lang"])["capabilities"]["canEdit"]
    assert member.patch(f"/api/v1/sections/{ids['sil']}/compliance", json={"code": "C"}).status_code == 200
    assert member.patch(f"/api/v1/sections/{ids['lang']}/compliance", json={"code": "C"}).status_code == 403
    assert member.patch(f"/api/v1/sections/{ids['sil']}/compliance", json={"skipped": True}).status_code == 403
    assert member.post(f"/api/v1/rfps/{rid}/compliance/assess", json={"overrideReason": "x"}).status_code == 403
    # Not allowed to override the gate without the admin permission, even as RFP owner-like runner.
    manager = _make_user(db, seeded.tenant_id, "desmgr@example.com", "Dee Manager", "manager", [seeded.des_id])
    db.commit()
    mc = user_client(app, manager.email)
    r = mc.post(f"/api/v1/rfps/{rid}/compliance/assess", json={"overrideReason": "please"})
    assert r.status_code == 403


# ---------------------------------------------------------------------------------------------- export


def test_matrix_export_xlsx_docx_vocabulary_mapping_and_injection_guard(
    as_admin: TestClient, cgw: ComplianceGateway
) -> None:
    rid, ids = _tender(as_admin)
    _answer(as_admin, ids["sil"], "We comply.")
    _answer(as_admin, ids["lang"], "We partly comply: Arabic on operator screens only.")
    _answer(as_admin, ids["brand"], "We propose a deviation: brand Y.")
    as_admin.post(f"/api/v1/rfps/{rid}/compliance/assess", json={})
    for sid in ids.values():
        as_admin.patch(f"/api/v1/sections/{sid}/compliance", json={"acceptSuggestion": True})
    as_admin.patch(f"/api/v1/sections/{ids['brand']}/compliance", json={"impact": "No cost impact"})

    r = as_admin.get(f"/api/v1/rfps/{rid}/compliance/export", params={"format": "xlsx", "internal": True})
    assert r.status_code == 200 and r.headers["x-unverified-rows"] == "3"
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb["Table of Compliance"]
    rows = [[c.value for c in row] for row in ws.iter_rows()]
    header = next(x for x in rows if x and x[0] == "Paragraph")
    assert header[:2] == ["Paragraph", "Description"] and header[-1] == "Clarification"
    codes = header[2:-1]
    assert codes == ["C", "CC", "N", "E", "A", "V", "na"]
    data = rows[rows.index(header) + 1 :]
    brand = next(x for x in data if x[1] == "The PLC shall be brand X.")
    assert brand[2 + codes.index("V")] == "Y" and sum(1 for c in brand[2:-1] if c == "Y") == 1
    assert brand[-1] == '\'=HYPERLINK("x")'  # formula-injection guard
    lang = next(x for x in data if x[1] == "Operator screens shall support Arabic.")
    assert lang[2 + codes.index("CC")] == "Y"
    dev = [[c.value for c in row] for row in wb["Deviation List"].iter_rows()]
    assert len(dev) == 2 and dev[1][2] == "The PLC shall be brand X." and dev[1][5] == "No cost impact"
    assert "Internal review" in wb.sheetnames
    assert (
        "Internal review"
        not in load_workbook(
            io.BytesIO(as_admin.get(f"/api/v1/rfps/{rid}/compliance/export", params={"format": "xlsx"}).content)
        ).sheetnames
    )

    d = as_admin.get(f"/api/v1/rfps/{rid}/compliance/export", params={"format": "docx"})
    assert d.status_code == 200
    doc = Document(io.BytesIO(d.content))
    cells = [c.text for t in doc.tables for row in t.rows for c in row.cells]
    assert "The PLC shall be brand X." in cells and "V" in cells

    # A customer vocabulary without "comply with clarification": the CC row has no equivalent -> clear 422.
    modec = as_admin.post(
        "/api/v1/compliance/vocabularies",
        json={
            "name": "Customer A",
            "domain": "DES",
            "codes": [
                {"code": "IC", "label": "In Compliance", "canonical": "comply"},
                {"code": "DEV", "label": "Deviation", "canonical": "deviation"},
            ],
        },
    ).json()
    bad = as_admin.get(f"/api/v1/rfps/{rid}/compliance/export", params={"vocabulary": modec["id"]})
    assert bad.status_code == 422 and bad.json()["code"] == "unmapped_compliance_codes"
    assert "CC" in bad.json()["detail"]
    as_admin.patch(f"/api/v1/sections/{ids['lang']}/compliance", json={"code": "C"})
    ok = as_admin.get(f"/api/v1/rfps/{rid}/compliance/export", params={"vocabulary": modec["id"]})
    wb = load_workbook(io.BytesIO(ok.content))
    header = next([c.value for c in row] for row in wb.active.iter_rows() if row[0].value == "Paragraph")
    assert header[2:-1] == ["IC", "DEV"]

    # Switching the RFP's vocabulary converts the statements through the canonical status.
    assert (
        as_admin.put(f"/api/v1/rfps/{rid}/compliance/vocabulary", json={"vocabularyId": modec["id"]}).status_code == 204
    )
    ov = _overview(as_admin, rid)
    assert ov["vocabulary"]["name"] == "Customer A"
    assert _row(ov, ids["brand"])["code"] == "DEV" and _row(ov, ids["sil"])["code"] == "IC"


# ---------------------------------------------------------------------------------------------- evidence


def test_evidence_links_uploads_domain_rules_and_missing_tracking(
    app, as_admin: TestClient, cgw: ComplianceGateway, seeded: Seeded, _storage
) -> None:  # type: ignore[no-untyped-def]
    rid, ids = _tender(as_admin)
    cert = _section(as_admin, rid, "ISO certificate", "Provide the ISO 9001 certificate.", responseFormat="upload")
    ov = _overview(as_admin, rid)
    assert _row(ov, cert)["evidenceRequired"] and ov["stats"]["missingEvidence"] == 1
    des_item = upload(as_admin, [("ISO.txt", b"ISO 9001 certificate of the fictional company.")], approve=True)[
        "items"
    ][0]
    rsbm_item = upload(as_admin, [("DCS.txt", b"CENTUM VP fictional note.")], domain="RSBM", approve=True)["items"][0]
    r = as_admin.post(
        f"/api/v1/sections/{cert}/evidence/library", json={"libraryItemId": des_item["id"], "note": "Valid to 2028"}
    )
    assert (
        r.status_code == 201
        and r.json()["items"][0]["name"] == "ISO"
        and r.json()["items"][0]["approval"] == "approved"
    )
    assert (
        as_admin.post(f"/api/v1/sections/{cert}/evidence/library", json={"libraryItemId": des_item["id"]}).status_code
        == 409
    )
    # RSBM content can never be linked as evidence on a DES-only RFP (same rule as drafting, D-053).
    assert (
        as_admin.post(f"/api/v1/sections/{cert}/evidence/library", json={"libraryItemId": rsbm_item["id"]}).status_code
        == 404
    )
    up = as_admin.post(
        f"/api/v1/sections/{cert}/evidence/files",
        files={"file": ("datasheet.pdf", text_pdf(["Fictional datasheet."]), "application/pdf")},
        data={"note": "Rev 3"},
    )
    assert up.status_code == 201 and len(up.json()["items"]) == 2
    fid = next(i["id"] for i in up.json()["items"] if i["kind"] == "file")
    dl = as_admin.get(f"/api/v1/evidence/{fid}/download")
    assert dl.status_code == 200 and dl.content.startswith(b"%PDF")
    evil = as_admin.post(
        f"/api/v1/sections/{cert}/evidence/files", files={"file": ("x.pdf", b"MZ\x00\x00", "application/pdf")}
    )
    assert evil.status_code == 400
    ov = _overview(as_admin, rid)
    assert _row(ov, cert)["evidenceCount"] == 2 and ov["stats"]["missingEvidence"] == 0
    summary = as_admin.get(f"/api/v1/rfps/{rid}/evidence").json()
    assert summary["totalLinks"] == 2 and summary["missing"] == 0 and summary["required"] == 1
    # Removing is a soft delete; the requirement is missing evidence again.
    left = as_admin.delete(f"/api/v1/sections/{cert}/evidence/{fid}").json()
    assert len(left["items"]) == 1
    assert as_admin.get(f"/api/v1/evidence/{fid}/download").status_code == 404
    # Evidence-required can be switched on for any requirement, and back to automatic.
    r = as_admin.put(f"/api/v1/sections/{ids['sil']}/evidence-required", json={"required": True}).json()
    assert r["required"] and not r["requiredAuto"]
    assert _overview(as_admin, rid)["stats"]["missingEvidence"] == 1
    assert as_admin.put(f"/api/v1/sections/{ids['sil']}/evidence-required", json={"required": None}).json()[
        "requiredAuto"
    ]
    # A user outside the RFP team cannot read or change evidence.
    member = user_client(app, seeded.member.email)
    assert member.get(f"/api/v1/sections/{cert}/evidence").status_code in (403, 404)
    assert member.get(f"/api/v1/evidence/{fid}/download").status_code == 404


def test_compliance_schema_stays_within_anthropic_grammar_limits() -> None:
    """D-038: flat items, every property required, no unions / refs / numeric limits."""
    from tests.test_library import _walk
    from yrfp.compliance.assess import schema

    nodes = list(_walk(schema(["C", "CC", "V"])))
    assert not [n for n in nodes if isinstance(n.get("type"), list) or {"anyOf", "oneOf", "$ref"} & set(n)]
    objects = [n for n in nodes if n.get("type") == "object"]
    assert all(set(n["required"]) == set(n["properties"]) and n["additionalProperties"] is False for n in objects)
    assert not [n for n in nodes if {"minimum", "maximum", "pattern", "format"} & set(n)]
    assert max(len(n.get("enum", [])) for n in nodes) <= 40
