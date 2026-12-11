"""Phase 4: requirement extraction (through the real gateway client against a simulated gateway), re-extraction,
completeness check, the Requirements grid API, section detail, assignments, responses, review workflow and the
permission matrix. All tender content is fictional."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.conftest import PASSWORD, Seeded, _make_user, login
from tests.factories import create_rfp, text_pdf
from yrfp.ai.client import GatewayClient, set_ai_client
from yrfp.core.config import get_settings
from yrfp.models import AiCall, AuditEvent, ExtractionFinding, Rfp

SPEC = text_pdf(
    [
        "1 Introduction\nThe Port Authority invites tenders for a terminal automation system.",
        "2 Technical Requirements\n2.1 Loading\nThe Contractor shall supply 5 loading bays.\n"
        "The system should support remote diagnostics.",
        "3 Quality\nThe Contractor shall hold ISO 9001 certification.\nA site survey is required before award.",
    ]
)


def node(
    ref: str, parent: str, number: str, heading: str, role: str, level: str, txt: str, cites: list[str], **kw: Any
) -> dict[str, Any]:
    return {
        "ref": ref,
        "parentRef": parent,
        "number": number,
        "heading": heading,
        "role": role,
        "requiredLevel": level,
        "responseFormat": kw.get("fmt", "prose"),
        "sectionType": kw.get("stype", "technical"),
        "text": txt,
        "citations": cites,
        "confidence": kw.get("conf", 80),
    }


NODES: list[dict[str, Any]] = [
    node("n1", "", "1", "Introduction", "informational", "none", "The Port Authority invites tenders.", ["F1 p.1"]),
    node("n2", "", "2", "Technical Requirements", "requirement", "none", "", ["F1 p.2"]),
    node("n3", "n2", "2.1", "Loading", "requirement", "none", "", ["F1 p.2"]),
    node(
        "n4",
        "n3",
        "",
        "Five loading bays",
        "requirement",
        "mandatory",
        "The Contractor shall supply 5 loading bays.",
        ["F1 p.2", "F7 p.1"],
    ),
    node(
        "n5",
        "n3",
        "",
        "Remote diagnostics",
        "requirement",
        "good_to_have",
        "The system should support remote diagnostics.",
        ["F1 p.2"],
    ),
    node("n6", "", "3", "Quality", "requirement", "none", "", ["F1 p.3"]),
    node(
        "n7",
        "n6",
        "",
        "ISO 9001",
        "requirement",
        "mandatory",
        "The Contractor shall hold ISO 9001 certification.",
        ["F1 p.3"],
        stype="compliance",
        fmt="upload",
    ),
    node(
        "n8", "n6", "", "Invented", "requirement", "mandatory", "Bidders shall be invented.", ["F1 p.99"]
    ),  # untraceable
    node(
        "n9",
        "",
        "",
        "Submit bid",
        "instruction",
        "mandatory",
        "Bids shall be submitted in two envelopes.",
        ["F1 p.1"],
        stype="submission",
    ),
]


class FakeGateway:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.nodes: list[dict[str, Any]] = copy.deepcopy(NODES)
        self.extract: Callable[[dict[str, Any]], dict[str, Any]] | None = None
        self.fail_extract: bool = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append(body)
        tier = "light"
        if body["skill"] == "extract-rfp-requirements":
            if self.fail_extract:
                return httpx.Response(502, json={"code": "provider_error", "detail": "AI provider error (500)."})
            data = self.extract(body) if self.extract else {"nodes": self.nodes}
            tier = "heavy"
        elif body["skill"] == "file-explainer":
            data = {"explainer": "Fictional tender."}
        else:
            data = {}
            tier = "heavy"
        return httpx.Response(
            200,
            json={
                "requestId": "gw",
                "provider": "mock",
                "model": "mock/claude-opus-5-5",
                "tier": tier,
                "stopReason": "end_turn",
                "text": json.dumps(data),
                "data": data,
                "usage": {"inputTokens": 100, "outputTokens": 50, "costUsd": 0.0},
                "redactions": 0,
                "injectionFlags": [],
                "latencyMs": 5,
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


def _sections(client: TestClient, rfp_id: str, **params: Any) -> dict[str, Any]:
    r = client.get(f"/api/v1/rfps/{rfp_id}/sections", params=params)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def _by_name(listing: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["name"]: i for i in listing["items"]}


def _user_client(app, email: str) -> TestClient:  # type: ignore[no-untyped-def]
    c = TestClient(app, headers={"X-Requested-With": "yrfp"})
    c.__enter__()
    login(c, email)
    return c


@pytest.fixture
def rfp(as_admin: TestClient, gateway: FakeGateway) -> dict[str, Any]:
    """A DES RFP whose upload is processed and extracted automatically (worker runs eagerly in tests)."""
    return create_rfp(as_admin, files=[("Spec.pdf", SPEC)])["rfp"]  # type: ignore[no-any-return]


# ---------------------------------------------------------------------------------------------- extraction


def test_upload_extracts_tree_with_verified_citations(
    as_admin: TestClient, rfp: dict[str, Any], gateway: FakeGateway, seeded: Seeded, db: Session
) -> None:
    listing = _sections(as_admin, rfp["id"])
    ex = listing["extraction"]
    assert ex["status"] == "ready" and ex["model"] == "mock/claude-opus-5-5"
    # The untraceable node (only a citation to a page that does not exist) is not imported.
    assert ex["stats"]["droppedNodes"] == 1 and ex["stats"]["droppedCitations"] == 2  # F1 p.99, F7 p.1
    items = _by_name(listing)
    assert "Invented" not in items
    assert [i["path"] for i in listing["items"]] == ["1", "2", "2.1", "2.1.1", "2.1.2", "3", "3.1", "4"]
    assert items["Technical Requirements"]["nodeKind"] == "group" and items["Technical Requirements"]["status"] is None
    assert items["Technical Requirements"]["requirementCount"] == 2
    assert items["Introduction"]["status"] == "acknowledged"  # informational leaves are acknowledged
    bays = items["Five loading bays"]
    assert bays["status"] == "pending" and bays["requiredLevel"] == "mandatory"
    assert bays["citations"] == [{"fileId": rfp["files"][0]["id"], "filename": "Spec.pdf", "label": "F1", "page": 2}]
    assert items["Remote diagnostics"]["requiredLevel"] == "good_to_have"
    assert items["ISO 9001"]["sectionType"] == "compliance" and items["ISO 9001"]["responseFormat"] == "upload"
    # Default owner: the RFP owner owns every leaf that needs work (not informational ones).
    assert [a["role"] for a in bays["assignees"]] == ["owner"] and bays["assignees"][0]["user"]["id"] == str(
        seeded.admin.id
    )
    assert items["Introduction"]["assignees"] == []
    stats = listing["stats"]
    assert (stats["requirements"], stats["instructions"], stats["informational"]) == (3, 1, 1)
    assert stats["draftedPct"] == 0

    # Completeness check: the "required" sentence no requirement covers is listed; covered ones are not.
    findings = as_admin.get(f"/api/v1/rfps/{rfp['id']}/extract-completeness").json()
    assert [f["text"] for f in findings] == ["A site survey is required before award."]
    assert findings[0]["pageNo"] == 3 and ex["openFindings"] == 1

    # The request: heavy tier, labelled pages, proposal type context, small schema; metered with the gateway's tier.
    req = next(r for r in gateway.requests if r["skill"] == "extract-rfp-requirements")
    assert req["tier"] == "heavy" and "[[F1 p.2]]" in req["documents"][0]["text"]
    assert "Missing a mandatory requirement" in req["system"]
    call = db.execute(select(AiCall).where(AiCall.skill == "extract-rfp-requirements")).scalar_one()
    assert call.tier == "heavy" and call.model == "mock/claude-opus-5-5"
    db.expire_all()
    assert db.get(Rfp, rfp["id"]).status == "extracted"  # type: ignore[union-attr]
    assert "rfp.requirements_extracted" in set(db.execute(select(AuditEvent.action)).scalars())


def test_reextract_is_idempotent_keeps_answers_and_lists_changes(
    as_admin: TestClient, rfp: dict[str, Any], gateway: FakeGateway, db: Session
) -> None:
    rid = rfp["id"]
    before = _by_name(_sections(as_admin, rid))
    bays = before["Five loading bays"]
    as_admin.post(f"/api/v1/sections/{bays['id']}/responses", json={"body": "We supply five bays."})

    # Same tender again: nothing duplicated, nothing changed.
    r = as_admin.post(f"/api/v1/rfps/{rid}/extract", json={})
    assert r.status_code == 202
    again = _sections(as_admin, rid)
    assert len(again["items"]) == len(before) and again["extraction"]["stats"]["added"] == 0
    assert again["extraction"]["stats"]["unchanged"] == len(before)
    assert db.execute(text("select count(*) from sections")).scalar() == len(before)

    # Amended tender: one clause reworded, one removed, one added.
    nodes = copy.deepcopy(NODES)
    nodes[3]["text"] = "The Contractor shall supply 6 loading bays."
    nodes[3]["heading"] = "Six loading bays"
    del nodes[4]  # remote diagnostics removed
    nodes.append(
        node("n10", "n6", "", "Audit", "requirement", "mandatory", "The Contractor shall allow audits.", ["F1 p.3"])
    )
    gateway.nodes = nodes
    as_admin.post(f"/api/v1/rfps/{rid}/extract", json={})
    listing = _sections(as_admin, rid)
    items = _by_name(listing)
    stats = listing["extraction"]["stats"]
    assert (stats["added"], stats["changed"], stats["removed"]) == (1, 1, 1)
    six = items["Six loading bays"]
    assert six["id"] == bays["id"] and six["changedByExtraction"] and six["previousText"].endswith("5 loading bays.")
    assert six["responsesCount"] == 1 and six["status"] == "drafted"  # the answer is kept
    assert "Remote diagnostics" not in items and "Audit" in items
    snap = listing["extraction"]["snapshot"]
    assert [x["name"] for x in snap["removed"]] == ["Remote diagnostics"] and len(snap["added"]) == 1

    # Restore the removed section from the snapshot.
    r = as_admin.post(f"/api/v1/rfps/{rid}/sections/snapshot/{snap['id']}/restore", json={})
    assert r.status_code == 200 and r.json()["updated"] == 1
    restored = _sections(as_admin, rid)
    assert "Remote diagnostics" in _by_name(restored) and restored["extraction"]["snapshot"] is None


def test_long_tender_is_extracted_in_chunks_without_duplicates(
    monkeypatch, as_admin: TestClient, gateway: FakeGateway
) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(get_settings(), "extract_chunk_pages", 1)

    def per_chunk(body: dict[str, Any]) -> dict[str, Any]:
        page = body["documents"][0]["text"]
        if "[[F1 p.1]]" in page:
            return {"nodes": [node("a", "", "5", "Technical", "requirement", "none", "", ["F1 p.1"])]}
        # The next chunk repeats the open heading and nests a clause under it by number.
        assert "5 - Technical" in body["instruction"]
        return {
            "nodes": [
                node("x", "", "5", "Technical", "requirement", "none", "", ["F1 p.2"]),
                node(
                    "b",
                    "5",
                    "5.1",
                    "Redundancy",
                    "requirement",
                    "mandatory",
                    "The system shall be redundant.",
                    ["F1 p.2"],
                ),
            ]
        }

    gateway.extract = per_chunk
    rfp = create_rfp(as_admin, files=[("Spec.pdf", text_pdf(["5 Technical", "5.1 The system shall be redundant."]))])
    listing = _sections(as_admin, rfp["rfp"]["id"])
    assert [(i["path"], i["nodeKind"]) for i in listing["items"]] == [("5", "group"), ("5.1", "leaf")]
    assert listing["extraction"]["stats"]["chunks"] == 2
    assert len([r for r in gateway.requests if r["skill"] == "extract-rfp-requirements"]) == 2


def test_failed_extraction_is_reported_and_status_restored(
    as_admin: TestClient, gateway: FakeGateway, db: Session
) -> None:
    gateway.fail_extract = True
    rfp = create_rfp(as_admin, files=[("Spec.pdf", SPEC)])["rfp"]
    ex = as_admin.get(f"/api/v1/rfps/{rfp['id']}/extraction").json()
    assert ex["status"] == "failed" and "provider error" in ex["error"]
    db.expire_all()
    assert db.get(Rfp, rfp["id"]).status == "new"  # type: ignore[union-attr]
    err = db.execute(select(AiCall).where(AiCall.status == "error")).scalars().all()
    assert err and err[-1].error_code == "provider_error"


def test_extract_endpoint_rules(as_admin: TestClient, gateway: FakeGateway, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    empty = create_rfp(as_admin)["rfp"]
    assert as_admin.post(f"/api/v1/rfps/{empty['id']}/extract", json={}).json()["code"] == "nothing_to_extract"
    monkeypatch.setattr(get_settings(), "ai_enabled", False)
    assert as_admin.post(f"/api/v1/rfps/{empty['id']}/extract", json={}).json()["code"] == "ai_disabled"


def test_findings_can_be_added_or_dismissed(as_admin: TestClient, rfp: dict[str, Any], db: Session) -> None:
    rid = rfp["id"]
    finding = as_admin.get(f"/api/v1/rfps/{rid}/extract-completeness").json()[0]
    r = as_admin.post(f"/api/v1/rfps/{rid}/findings/{finding['id']}/add")
    assert r.status_code == 201, r.text
    added = r.json()
    assert added["source"] == "manual" and added["requirementText"] == finding["text"]
    assert added["citations"][0]["page"] == 3 and added["citations"][0]["label"] == "F1"
    quality = _by_name(_sections(as_admin, rid))["Quality"]
    assert added["parentId"] == quality["id"]  # placed under the section that cites that page
    assert as_admin.get(f"/api/v1/rfps/{rid}/extract-completeness").json() == []
    # Re-extraction keeps the manual section and does not raise the handled finding again.
    as_admin.post(f"/api/v1/rfps/{rid}/extract", json={})
    assert added["id"] in {i["id"] for i in _sections(as_admin, rid)["items"]}
    assert as_admin.get(f"/api/v1/rfps/{rid}/extract-completeness").json() == []
    assert db.execute(select(ExtractionFinding.status)).scalars().all() == ["added"]


# ---------------------------------------------------------------------------------------------- grid & editing


def test_filters_presets_and_search(as_admin: TestClient, rfp: dict[str, Any]) -> None:
    rid = rfp["id"]
    only_mandatory_text = _sections(as_admin, rid, q="ISO 9001")
    assert [(i["name"], i["matched"]) for i in only_mandatory_text["items"]] == [("Quality", False), ("ISO 9001", True)]
    instr = _sections(as_admin, rid, type="instruction")
    assert [i["name"] for i in instr["items"] if i["matched"]] == ["Submit bid"]
    mine = _sections(as_admin, rid, preset="my_open")  # admin is the RFP owner -> owns every open leaf
    assert {i["name"] for i in mine["items"] if i["matched"]} == {
        "Five loading bays",
        "Remote diagnostics",
        "ISO 9001",
        "Submit bid",
    }
    assert _sections(as_admin, rid, preset="approved")["items"] == []
    assert _sections(as_admin, rid, sectionType="compliance")["items"][-1]["name"] == "ISO 9001"


def test_manual_section_edit_override_and_delete(as_admin: TestClient, rfp: dict[str, Any], db: Session) -> None:
    rid = rfp["id"]
    items = _by_name(_sections(as_admin, rid))
    r = as_admin.post(
        f"/api/v1/rfps/{rid}/sections",
        json={"parentId": items["Loading"]["id"], "name": "Spare parts", "requirementText": "Two years of spares."},
    )
    assert r.status_code == 201
    spare = r.json()
    assert spare["path"] == "2.1.3" and spare["source"] == "manual" and spare["status"] == "pending"

    # Type override is audited with old and new value; stale version -> 412.
    sid = items["Remote diagnostics"]["id"]
    r = as_admin.patch(f"/api/v1/sections/{sid}", json={"nodeRole": "informational"}, headers={"If-Match": "1"})
    assert r.status_code == 200 and r.json()["status"] == "acknowledged" and r.json()["nodeRoleOverridden"]
    assert as_admin.patch(f"/api/v1/sections/{sid}", json={"name": "X"}, headers={"If-Match": "1"}).status_code == 412
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "section.type_override")).scalar_one()
    assert ev.before == {"node_role": "requirement"} and ev.after == {"node_role": "informational"}
    activity = as_admin.get(f"/api/v1/sections/{sid}/audit").json()
    assert activity[0]["action"] == "section.type_override" and activity[0]["actor"]["email"] == "admin@example.com"

    # Re-extraction does not undo the override.
    as_admin.post(f"/api/v1/rfps/{rid}/extract", json={})
    assert _by_name(_sections(as_admin, rid))["Remote diagnostics"]["nodeRole"] == "informational"

    # Deleting a group deletes its children; a re-extraction does not bring back what a person deleted.
    assert as_admin.delete(f"/api/v1/sections/{items['Loading']['id']}").status_code == 204
    names = set(_by_name(_sections(as_admin, rid)))
    assert not names & {"Loading", "Five loading bays", "Spare parts"}
    as_admin.post(f"/api/v1/rfps/{rid}/extract", json={})
    assert "Loading" not in _by_name(_sections(as_admin, rid))
    assert _by_name(_sections(as_admin, rid))["Technical Requirements"]["nodeKind"] == "leaf"


def test_bulk_assign_is_all_or_nothing(as_admin: TestClient, rfp: dict[str, Any], seeded: Seeded) -> None:
    rid = rfp["id"]
    items = _by_name(_sections(as_admin, rid))
    leaves = [items["Five loading bays"]["id"], items["ISO 9001"]["id"]]
    url = f"/api/v1/rfps/{rid}/sections/bulk-assign"
    # Introduction has no owner -> contributor assignment is rejected for it, and nothing changes.
    bad = as_admin.post(
        url,
        json={
            "sectionIds": [*leaves, items["Introduction"]["id"]],
            "userId": str(seeded.member.id),
            "role": "contributor",
        },
    )
    assert bad.status_code == 400 and bad.json()["code"] == "bulk_assign_rejected"
    assert bad.json()["errors"] == [{"sectionId": items["Introduction"]["id"], "reason": "owner_required"}]
    assert all(len(a["assignees"]) == 1 for a in _by_name(_sections(as_admin, rid)).values() if a["id"] in leaves)
    ok = as_admin.post(
        url,
        json={"sectionIds": leaves, "userId": str(seeded.member.id), "role": "contributor", "targetDate": "2027-01-10"},
    )
    assert ok.status_code == 200 and ok.json()["updated"] == 2
    after = _by_name(_sections(as_admin, rid))["ISO 9001"]
    assert {a["role"] for a in after["assignees"]} == {"owner", "contributor"} and after["targetDate"] == "2027-01-10"
    # The assignee joined the RFP team, so they can see the RFP (team rule).
    team = as_admin.get(f"/api/v1/rfps/{rid}").json()["members"]
    assert any(m["user"]["id"] == str(seeded.member.id) and m["role"] == "contributor" for m in team)
    # A user outside the RFP's domains cannot be assigned.
    r = as_admin.post(url, json={"sectionIds": leaves, "userId": str(seeded.manager.id), "role": "reviewer"})
    assert r.json()["code"] == "user_not_in_domain"


# ---------------------------------------------------------------------------------------------- workflow


def test_response_versions_review_workflow_and_self_approval(
    app,
    as_admin: TestClient,
    rfp: dict[str, Any],
    seeded: Seeded,
    db: Session,  # type: ignore[no-untyped-def]
) -> None:
    rid = rfp["id"]
    sid = _by_name(_sections(as_admin, rid))["Five loading bays"]["id"]
    as_admin.post(f"/api/v1/sections/{sid}/assignees", json={"userId": str(seeded.member.id), "role": "contributor"})
    member = _user_client(app, seeded.member.email)

    # Contributor writes v1 and v2; a stale base version is refused (409).
    d = member.post(f"/api/v1/sections/{sid}/responses", json={"body": "Five bays.", "baseVersionNo": None}).json()
    assert d["section"]["status"] == "drafted" and d["responses"][0]["versionNo"] == 1
    member.post(f"/api/v1/sections/{sid}/responses", json={"body": "Five bays, 2 spare.", "baseVersionNo": 1})
    stale = member.post(f"/api/v1/sections/{sid}/responses", json={"body": "Old edit", "baseVersionNo": 1})
    assert stale.status_code == 409 and stale.json()["code"] == "version_conflict"
    db.expire_all()
    assert db.get(Rfp, rid).status == "in_progress"  # type: ignore[union-attr]

    # Submit; the contributor cannot approve (not a reviewer); the admin (not the author) can.
    d = member.post(f"/api/v1/sections/{sid}/submit").json()
    assert d["section"]["status"] == "submitted"
    assert member.post(f"/api/v1/sections/{sid}/approve", json={}).json()["code"] == "not_reviewer"
    # Request changes needs a comment (422), then the contributor revises and resubmits.
    assert as_admin.post(f"/api/v1/sections/{sid}/request-changes", json={"comment": " "}).status_code == 422
    d = as_admin.post(f"/api/v1/sections/{sid}/request-changes", json={"comment": "Add the spare bay layout."}).json()
    assert d["section"]["status"] == "changes_requested" and d["comments"][-1]["body"] == "Add the spare bay layout."
    member.post(f"/api/v1/sections/{sid}/responses", json={"body": "Five bays plus layout."})
    member.post(f"/api/v1/sections/{sid}/submit")
    d = as_admin.post(f"/api/v1/sections/{sid}/approve", json={"comment": "Good"}).json()
    assert d["section"]["status"] == "approved" and [r["action"] for r in d["reviews"]][:2] == ["approve", "submit"]
    stats = _sections(as_admin, rid)["stats"]
    assert stats["requirementsApproved"] == 1 and stats["requirementsDrafted"] == 1 and stats["draftedPct"] == 33

    # Editing an approved answer needs re-approval and drops out of the approved count.
    d = as_admin.post(f"/api/v1/sections/{sid}/responses", json={"body": "Admin edit."}).json()
    assert d["section"]["status"] == "drafted" and d["section"]["needsReapproval"]
    assert _sections(as_admin, rid)["stats"]["requirementsApproved"] == 0
    # The admin wrote the current answer but owns the RFP and the section -> may approve it (D-045).
    assert as_admin.get(f"/api/v1/sections/{sid}").json()["capabilities"]["canReview"] is True
    d = as_admin.post(f"/api/v1/sections/{sid}/approve", json={}).json()
    assert d["section"]["status"] == "approved" and not d["section"]["needsReapproval"]
    # Promote an earlier version: it becomes current; history stays readable.
    v1 = next(x for x in d["responses"] if x["versionNo"] == 1)
    d = member.post(f"/api/v1/sections/{sid}/responses/{v1['id']}/promote").json()
    assert next(x for x in d["responses"] if x["isCurrent"])["versionNo"] == 1 and len(d["responses"]) == 4

    # Review history is immutable.
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE review_actions SET comment = 'x'"))
    db.rollback()


def test_instruction_confirm_comments_and_informational(as_admin: TestClient, rfp: dict[str, Any]) -> None:
    items = _by_name(_sections(as_admin, rfp["id"]))
    instr = items["Submit bid"]["id"]
    assert (
        as_admin.post(f"/api/v1/sections/{instr}/responses", json={"body": "x"}).json()["code"] == "no_response_needed"
    )
    d = as_admin.post(f"/api/v1/sections/{instr}/confirm").json()
    assert d["section"]["status"] == "confirmed"
    assert _sections(as_admin, rfp["id"])["stats"]["instructionsConfirmed"] == 1
    intro = items["Introduction"]["id"]
    assert (
        as_admin.post(f"/api/v1/sections/{intro}/responses", json={"body": "x"}).json()["code"] == "no_response_needed"
    )
    c = as_admin.post(f"/api/v1/sections/{intro}/comments", json={"body": "Background only."}).json()
    r = as_admin.post(f"/api/v1/sections/{intro}/comments/{c['id']}/resolve").json()
    assert r["resolvedBy"]["email"] == "admin@example.com"
    detail = as_admin.get(f"/api/v1/sections/{intro}").json()
    assert detail["comments"][0]["body"] == "Background only." and detail["rfpTitle"]


# ---------------------------------------------------------------------------------------------- permissions


def test_permission_matrix(app, as_admin: TestClient, rfp: dict[str, Any], seeded: Seeded, db: Session) -> None:  # type: ignore[no-untyped-def]
    rid = rfp["id"]
    items = _by_name(_sections(as_admin, rid))
    sid = items["Five loading bays"]["id"]

    # Team member in DES but not on the team: 404 everywhere (no existence leak).
    member = _user_client(app, seeded.member.email)
    assert member.get(f"/api/v1/rfps/{rid}/sections").status_code == 404
    assert member.get(f"/api/v1/sections/{sid}").status_code == 404
    # RSBM manager: other domain -> 404, even with manage_rfps.
    manager = _user_client(app, seeded.manager.email)
    assert manager.get(f"/api/v1/sections/{sid}").status_code == 404
    assert manager.post(f"/api/v1/rfps/{rid}/extract", json={}).status_code == 404

    # On the team as reviewer: can read, comment and review, but not restructure, assign or answer.
    as_admin.put(f"/api/v1/rfps/{rid}/members", json={"userId": str(seeded.member.id), "role": "reviewer"})
    assert member.get(f"/api/v1/rfps/{rid}/sections").status_code == 200
    d = member.get(f"/api/v1/sections/{sid}").json()
    assert d["capabilities"] == {
        "canEditDetails": False,
        "canAssign": False,
        "canRespond": False,
        "canSubmit": False,
        "canReview": False,
        "canConfirm": False,
    }
    assert member.patch(f"/api/v1/sections/{sid}", json={"name": "x"}).json()["code"] == "not_rfp_manager"
    assert member.post(f"/api/v1/rfps/{rid}/extract", json={}).json()["code"] == "not_rfp_manager"
    assert member.post(f"/api/v1/rfps/{rid}/sections", json={"name": "x"}).json()["code"] == "not_rfp_manager"
    r = member.post(f"/api/v1/sections/{sid}/assignees", json={"userId": str(seeded.member.id), "role": "owner"})
    assert r.json()["code"] == "cannot_assign"
    assert member.post(f"/api/v1/sections/{sid}/responses", json={"body": "x"}).json()["code"] == "not_assigned"
    assert member.post(f"/api/v1/sections/{sid}/comments", json={"body": "Looks fine"}).status_code == 201

    # Section reviewer may review the admin's answer.
    as_admin.post(f"/api/v1/sections/{sid}/assignees", json={"userId": str(seeded.member.id), "role": "reviewer"})
    as_admin.post(f"/api/v1/sections/{sid}/responses", json={"body": "Five bays."})
    assert member.get(f"/api/v1/sections/{sid}").json()["capabilities"]["canReview"] is True
    assert member.post(f"/api/v1/sections/{sid}/approve", json={}).json()["section"]["status"] == "approved"

    # A joint DES + RSBM RFP is visible to the RSBM manager, who manages RFPs and may extract there.
    joint = create_rfp(as_admin, types=["DES-TMS", "RSBM"], files=[("Spec.pdf", SPEC)])["rfp"]
    assert manager.get(f"/api/v1/rfps/{joint['id']}/sections").status_code == 200
    assert manager.post(f"/api/v1/rfps/{joint['id']}/extract", json={}).status_code == 202

    # A DES approver (approve_rfp, view_all_rfps) can approve without being assigned, but cannot answer.
    approver = _make_user(db, seeded.tenant_id, "des.approver@example.com", "Dee Approver", "approver", [seeded.des_id])
    db.commit()
    appr = _user_client(app, approver.email)
    sid2 = items["ISO 9001"]["id"]
    as_admin.post(f"/api/v1/sections/{sid2}/responses", json={"body": "Certificate attached."})
    assert appr.post(f"/api/v1/sections/{sid2}/responses", json={"body": "x"}).status_code == 403
    assert appr.post(f"/api/v1/sections/{sid2}/approve", json={}).json()["section"]["status"] == "approved"

    # Archived RFP: read-only.
    as_admin.post(f"/api/v1/rfps/{rid}/archive")
    assert as_admin.post(f"/api/v1/sections/{sid}/comments", json={"body": "x"}).json()["code"] == "rfp_archived"
    assert as_admin.get(f"/api/v1/rfps/{rid}/sections").json()["canManage"] is False
    assert PASSWORD  # fixture credential reused for extra users


# ---------------------------------------------------------------------------------------------- schema guard


def _walk(schema: Any) -> Iterator[dict[str, Any]]:
    if isinstance(schema, dict):
        yield schema
        for v in schema.values():
            yield from _walk(v)
    elif isinstance(schema, list):
        for v in schema:
            yield from _walk(v)


def test_extraction_schema_stays_within_anthropic_grammar_limits() -> None:
    """D-038: no unions, every property required, citations as strings, flat list (no recursion)."""
    from yrfp.requirements.extraction import EXTRACTION_SCHEMA

    nodes = list(_walk(EXTRACTION_SCHEMA))
    assert not [n for n in nodes if isinstance(n.get("type"), list) or "anyOf" in n or "oneOf" in n or "$ref" in n]
    objects = [n for n in nodes if n.get("type") == "object"]
    assert len(objects) == 2  # root + node: no nested objects
    assert all(set(n["required"]) == set(n["properties"]) and n["additionalProperties"] is False for n in objects)
    item = EXTRACTION_SCHEMA["properties"]["nodes"]["items"]
    assert item["properties"]["citations"]["items"] == {"type": "string"}
    assert not [n for n in nodes if {"minimum", "maximum", "pattern", "format"} & set(n)]
    assert len(json.dumps(EXTRACTION_SCHEMA)) < 2500


def test_merge_nodes_falls_back_to_clause_numbers() -> None:
    from yrfp.requirements.extraction import merge_nodes

    files = [{"label": "F1", "fileId": "00000000-0000-0000-0000-000000000001", "filename": "S.pdf", "pages": 2}]
    roots, stats = merge_nodes(
        [
            {
                "nodes": [
                    node("a", "", "7", "Safety", "requirement", "none", "", ["F1 p.1"]),
                    node("b", "", "7.2", "SIL", "requirement", "mandatory", "Loops shall meet SIL 2.", ["f1 p.2"]),
                    node("c", "zz", "", "Dup", "requirement", "mandatory", "Same text.", ["F1 p.1"]),
                    node("d", "", "", "Dup", "requirement", "mandatory", "Same text.", ["F1 p.1"]),
                    node("e", "", "", "", "requirement", "mandatory", "", ["F1 p.1"]),
                ]
            }
        ],
        files,
    )
    # 7.2 nests under 7 by its number; un-numbered top-level nodes get their position as path.
    assert [r.path for r in roots] == ["7", "2", "3"] and roots[0].children[0].path == "7.2"
    assert roots[1].key != roots[2].key and stats["droppedNodes"] == 1


def test_reworded_clause_matches_but_unrelated_clause_does_not() -> None:
    """Amendment matching compares content words, not the shared obligation boilerplate."""
    from yrfp.requirements.extraction import _similarity

    assert (
        _similarity(
            "The Contractor shall supply five loading bays with arms.",
            "The Contractor shall supply six loading bays with arms.",
        )
        >= 0.5
    )
    assert (
        _similarity(
            "The Contractor shall provide weighbridge integration.", "The Contractor shall provide driver kiosks."
        )
        == 0.0
    )


def test_self_approval_only_for_section_or_rfp_owner(
    app,
    as_admin: TestClient,
    rfp: dict[str, Any],
    seeded: Seeded,  # type: ignore[no-untyped-def]
) -> None:
    """Q-44 / D-045: owners may approve their own answer; a contributor-reviewer may not."""
    sid = _by_name(_sections(as_admin, rfp["id"]))["ISO 9001"]["id"]
    for role in ("contributor", "reviewer"):
        as_admin.post(f"/api/v1/sections/{sid}/assignees", json={"userId": str(seeded.member.id), "role": role})
    member = _user_client(app, seeded.member.email)
    member.post(f"/api/v1/sections/{sid}/responses", json={"body": "Certificate ISO-1 attached."})
    assert member.get(f"/api/v1/sections/{sid}").json()["capabilities"]["canReview"] is False
    r = member.post(f"/api/v1/sections/{sid}/approve", json={})
    assert r.status_code == 403 and r.json()["code"] == "self_approval"
    rc = member.post(f"/api/v1/sections/{sid}/request-changes", json={"comment": "x"})
    assert rc.json()["code"] == "self_approval"

    # Made section owner, the same user may approve their own answer.
    as_admin.post(f"/api/v1/sections/{sid}/assignees", json={"userId": str(seeded.member.id), "role": "owner"})
    assert member.post(f"/api/v1/sections/{sid}/approve", json={}).json()["section"]["status"] == "approved"


def test_removing_a_team_member_releases_their_sections(
    app,
    as_admin: TestClient,
    rfp: dict[str, Any],
    seeded: Seeded,
    db: Session,  # type: ignore[no-untyped-def]
) -> None:
    rid = rfp["id"]
    items = _by_name(_sections(as_admin, rid))
    bays, iso = items["Five loading bays"]["id"], items["ISO 9001"]["id"]
    as_admin.post(f"/api/v1/sections/{bays}/assignees", json={"userId": str(seeded.member.id), "role": "owner"})
    as_admin.post(f"/api/v1/sections/{iso}/assignees", json={"userId": str(seeded.member.id), "role": "reviewer"})
    member = _user_client(app, seeded.member.email)
    assert member.get(f"/api/v1/sections/{bays}").status_code == 200  # joined the team through the assignment

    assert as_admin.delete(f"/api/v1/rfps/{rid}/members/{seeded.member.id}").status_code == 200
    after = _by_name(_sections(as_admin, rid))
    assert [(a["user"]["id"], a["role"]) for a in after["Five loading bays"]["assignees"]] == [
        (str(seeded.admin.id), "owner")
    ]  # the owned section went back to the RFP owner
    assert all(a["user"]["id"] != str(seeded.member.id) for a in after["ISO 9001"]["assignees"])
    assert member.get(f"/api/v1/sections/{bays}").status_code == 404
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "rfp.member_remove")).scalar_one()
    assert ev.after == {"section_assignments_removed": 2}


def test_edge_cases_and_denials(
    app,
    as_admin: TestClient,
    rfp: dict[str, Any],
    seeded: Seeded,
    db: Session,  # type: ignore[no-untyped-def]
) -> None:
    rid = rfp["id"]
    items = _by_name(_sections(as_admin, rid))
    group, leaf, intro = items["Quality"]["id"], items["ISO 9001"]["id"], items["Introduction"]["id"]

    # Filters: unassigned sections, a specific assignee, a status.
    unassigned = {i["name"] for i in _sections(as_admin, rid, assignee="none")["items"] if i["matched"]}
    assert "Introduction" in unassigned and "ISO 9001" not in unassigned
    mine = _sections(as_admin, rid, assignee=str(seeded.admin.id))
    assert "ISO 9001" in {i["name"] for i in mine["items"] if i["matched"]}
    assert {i["name"] for i in _sections(as_admin, rid, status="acknowledged")["items"] if i["matched"]} == {
        "Introduction"
    }

    # Groups take no answer; submitting / approving without an answer is refused; confirm only for instructions.
    assert (
        as_admin.post(f"/api/v1/sections/{group}/responses", json={"body": "x"}).json()["code"] == "no_response_needed"
    )
    assert as_admin.post(f"/api/v1/sections/{leaf}/submit").json()["code"] == "invalid_section_status"
    assert as_admin.post(f"/api/v1/sections/{leaf}/approve", json={}).json()["code"] == "invalid_section_status"
    assert as_admin.post(f"/api/v1/sections/{leaf}/confirm").json()["code"] == "invalid_section_status"

    # Extraction already running -> 409; a finding/snapshot that does not exist -> 404; bad ids -> 400.
    db.execute(text("UPDATE rfp_extractions SET status = 'running'"))
    db.commit()
    assert as_admin.post(f"/api/v1/rfps/{rid}/extract", json={}).json()["code"] == "extraction_running"
    db.execute(text("UPDATE rfp_extractions SET status = 'ready'"))
    db.commit()
    missing = "00000000-0000-7000-8000-000000000000"
    assert as_admin.post(f"/api/v1/rfps/{rid}/findings/{missing}/dismiss").status_code == 404
    assert as_admin.post(f"/api/v1/rfps/{rid}/sections/snapshot/{missing}/restore", json={}).status_code == 404
    bad = as_admin.post(
        f"/api/v1/rfps/{rid}/sections/bulk-assign",
        json={"sectionIds": ["nope"], "userId": str(seeded.admin.id), "role": "owner"},
    )
    assert bad.json()["errors"] == [{"sectionId": "nope", "reason": "invalid_id"}]
    assert (
        as_admin.post(f"/api/v1/rfps/{rid}/sections", json={"name": "x", "parentId": missing}).json()["code"]
        == "invalid_parent"
    )

    # Dismissing a finding keeps it from coming back; a handled finding cannot be handled again.
    finding = as_admin.get(f"/api/v1/rfps/{rid}/extract-completeness").json()[0]
    assert as_admin.post(f"/api/v1/rfps/{rid}/findings/{finding['id']}/dismiss").status_code == 204
    assert as_admin.post(f"/api/v1/rfps/{rid}/findings/{finding['id']}/add").json()["code"] == "finding_closed"
    as_admin.post(f"/api/v1/rfps/{rid}/extract", json={})
    assert as_admin.get(f"/api/v1/rfps/{rid}/extract-completeness").json() == []

    # Team contributor: may comment, may not resolve someone else's comment, set target dates or promote versions.
    as_admin.put(f"/api/v1/rfps/{rid}/members", json={"userId": str(seeded.member.id), "role": "contributor"})
    member = _user_client(app, seeded.member.email)
    c = as_admin.post(f"/api/v1/sections/{intro}/comments", json={"body": "Admin note"}).json()
    assert member.post(f"/api/v1/sections/{intro}/comments/{c['id']}/resolve").json()["code"] == "cannot_resolve"
    assert (
        member.put(f"/api/v1/sections/{leaf}/target-date", json={"targetDate": "2027-02-01"}).json()["code"]
        == "cannot_assign"
    )
    as_admin.post(f"/api/v1/sections/{leaf}/responses", json={"body": "v1"})
    rid1 = as_admin.get(f"/api/v1/sections/{leaf}").json()["responses"][0]["id"]
    assert member.post(f"/api/v1/sections/{leaf}/responses/{rid1}/promote").json()["code"] == "not_assigned"
    # Removing an assignee that does not exist -> 404.
    r = as_admin.delete(f"/api/v1/sections/{leaf}/assignees/{seeded.member.id}", params={"role": "reviewer"})
    assert r.status_code == 404


def test_dense_chunk_is_split_by_pages_when_the_answer_is_cut_off() -> None:
    """D-097: a chunk whose extraction exceeds one answer is split in two by its page markers."""
    from yrfp.ai.client import AiDocument
    from yrfp.requirements.extraction import Chunk, split_chunk

    text = "".join(f"[[F1 p.{n}]]\nThe system shall do thing {n}.\n" for n in range(1, 6))
    halves = split_chunk(Chunk([AiDocument(label="F1", title="spec.pdf", text=text)], "F1 p.1", "F1 p.5"))
    assert halves is not None
    a, b = halves
    assert (a.first, a.last, b.first, b.last) == ("F1 p.1", "F1 p.2", "F1 p.3", "F1 p.5")
    assert "thing 2" in a.documents[0].text and "thing 3" in b.documents[0].text
    single = Chunk([AiDocument(label="F1", title="x", text="[[F1 p.1]]\nOnly one page.")], "F1 p.1", "F1 p.1")
    assert split_chunk(single) is None


def test_reextract_keeps_the_master_code_of_unchanged_clauses(
    as_admin: TestClient, gateway: FakeGateway, db: Session
) -> None:
    """A re-extraction re-codes new and reworded clauses only: an unchanged clause keeps its code, so proposal
    sections are not switched on and off between runs."""
    gateway.nodes = [{**n, "masterCode": "D2"} for n in copy.deepcopy(NODES)]
    rid = create_rfp(as_admin, files=[("Spec.pdf", SPEC)], types=["DES-TMS"])["rfp"]["id"]
    first = _by_name(_sections(as_admin, rid))
    assert first["Five loading bays"]["masterCode"] == "D2"

    nodes = [{**n, "masterCode": "D8"} for n in copy.deepcopy(NODES)]  # the model now answers differently
    nodes[3]["text"] = "The Contractor shall supply 6 loading bays."
    nodes[3]["heading"] = "Six loading bays"
    gateway.nodes = nodes
    as_admin.post(f"/api/v1/rfps/{rid}/extract", json={})
    items = _by_name(_sections(as_admin, rid))
    assert items["Remote diagnostics"]["masterCode"] == "D2"  # unchanged clause: code kept
    assert items["Six loading bays"]["masterCode"] == "D8"  # reworded clause: re-coded
