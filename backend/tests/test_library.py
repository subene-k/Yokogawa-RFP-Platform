"""Phase 5: Content Library (ingest, tags, versions, sharing, search), AI drafting with verified citations, library
matches, publish, bulk draft, response guidelines, cross-domain and proposal-type leakage. Fictional content only."""

from __future__ import annotations

import hashlib
import io
import itertools
import json
import math
import re
import zipfile
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from tests.conftest import Seeded, _make_user, login
from tests.factories import create_rfp, text_pdf
from yrfp.ai.client import GatewayClient, set_ai_client
from yrfp.core.config import get_settings
from yrfp.models import AiCall, AuditEvent, LibraryChunk, LibraryItem

# ---------------------------------------------------------------------------------------------- fake gateway


def hash_vector(t: str) -> list[float]:
    words = [w for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in {"the", "a", "of", "and", "shall", "to"}]
    vec = [0.0] * 1024
    for f in words + [f"{a}_{b}" for a, b in itertools.pairwise(words)]:
        h = hashlib.blake2b(f.encode(), digest_size=8).digest()
        vec[int.from_bytes(h[:4], "big") % 1024] += 1.0 if h[4] % 2 == 0 else -1.0
    n = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / n for v in vec]


class FakeGateway:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.fail_draft: bool | str = False
        self.fail_embed = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append({**body, "path": request.url.path})
        if request.url.path == "/v1/embed":
            if self.fail_embed:
                return httpx.Response(
                    503, json={"code": "embedder_loading", "detail": "The embedding model is loading."}
                )
            return httpx.Response(
                200,
                json={
                    "requestId": "e",
                    "provider": "mock",
                    "model": "mock-embed-1024",
                    "dimensions": 1024,
                    "vectors": [hash_vector(t) for t in body["texts"]],
                    "inputChars": 10,
                    "latencyMs": 1,
                },
            )
        skill = body["skill"]
        docs = {d["label"]: d["text"] for d in body.get("documents", [])}
        data: dict[str, Any]
        if skill == "auto-tag":
            text_all = " ".join(docs.values()).lower()
            props = body["jsonSchema"]["properties"]
            data = {
                k: next((v for v in p.get("enum", []) if v.lower() in text_all), "none")
                for k, p in props.items()
                if p.get("type") == "string"
            }
            data["industry"] = "Space Mining"  # outside the vocabulary -> must be discarded
            codes = props["proposalTypes"]["items"]["enum"]
            data["proposalTypes"] = [c for c in codes if c == "DES-TMS" and "terminal" in text_all]
        elif skill in ("rfp-generator", "rfp-refine-response"):
            if self.fail_draft == "no_credit":
                return httpx.Response(
                    502, json={"code": "provider_no_credit", "detail": "The AI provider account has run out of credit."}
                )
            if self.fail_draft:
                return httpx.Response(502, json={"code": "provider_error", "detail": "AI provider error (500)."})
            labels = re.findall(r"\[\[(L\d+)\]\]", docs.get("LIB", ""))
            if not labels:
                data = {
                    "paragraphs": [{"text": "No content.", "citations": []}],
                    "gaps": ["Nothing found"],
                    "confidence": 5,
                }
            else:
                prefix = "Refined. " if skill == "rfp-refine-response" else ""
                data = {
                    "paragraphs": [
                        {"text": f"{prefix}Answer based on {labels[0]}.", "citations": [labels[0], "L99"]},
                        {"text": "Unsupported closing claim.", "citations": []},
                    ],
                    "gaps": [],
                    "confidence": 77,
                }
        elif skill == "file-explainer":
            data = {"explainer": "Fictional file."}
        else:
            data = {"nodes": []} if skill == "extract-rfp-requirements" else {}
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
def gateway(monkeypatch) -> Iterator[FakeGateway]:  # type: ignore[no-untyped-def]
    settings = get_settings()
    monkeypatch.setattr(settings, "ai_enabled", True)
    monkeypatch.setattr(settings, "gateway_service_token", SecretStr("s" * 40))
    fake = FakeGateway()
    set_ai_client(
        GatewayClient(
            settings, http=httpx.Client(base_url="http://gw.test", transport=httpx.MockTransport(fake.handler))
        )
    )
    yield fake
    set_ai_client(None)


def upload(client: TestClient, files: list[tuple[str, bytes]], expect: int = 201, **meta: Any) -> dict[str, Any]:
    data = {"domain": "DES", **meta}
    r = client.post(
        "/api/v1/library/items",
        data={"data": json.dumps(data)},
        files=[("files", (n, b, "application/octet-stream")) for n, b in files],
    )
    assert r.status_code == expect, r.text
    return r.json()  # type: ignore[no-any-return]


def user_client(app, email: str) -> TestClient:  # type: ignore[no-untyped-def]
    c = TestClient(app, headers={"X-Requested-With": "yrfp"})
    c.__enter__()
    login(c, email)
    return c


TMS_DOC = text_pdf(
    [
        "Terminal automation brochure\nOur terminal management system controls truck loading bays."
        "\nThe overfill protection is certified to SIL 2."
    ]
)
BLEND_DOC = text_pdf(
    ["Blending brochure\nOn-line blending with ratio control for gasoline.\nBlend property control reduces giveaway."]
)
RSBM_DOC = text_pdf(
    [
        "DCS brochure\nCENTUM VP distributed control system with redundant controllers."
        "\nOverfill protection is certified to SIL 3."
    ]
)


# ---------------------------------------------------------------------------------------------- ingest & curation


def test_upload_indexes_chunks_embeds_and_tags_from_vocabulary_only(
    as_admin: TestClient, gateway: FakeGateway, db: Session
) -> None:
    res = upload(as_admin, [("TMS brochure.pdf", TMS_DOC)], approve=True)
    item = res["items"][0]
    d = as_admin.get(f"/api/v1/library/items/{item['id']}").json()
    assert d["indexStatus"] == "indexed" and d["chunkCount"] == 1 and d["pageCount"] == 1
    assert d["embeddingModel"] == "mock-embed-1024" and d["approval"] == "approved" and d["domainCode"] == "DES"
    values = {t["dimension"]: t["value"] for t in d["tags"]}
    assert values.get("product") == "Terminal Management System" and "industry" not in values  # off-vocab discarded
    assert [t["code"] for t in d["proposalTypes"]] == ["DES-TMS"] and d["proposalTypes"][0]["source"] == "ai"
    chunk = db.execute(select(LibraryChunk)).scalar_one()
    assert len(chunk.embedding or []) == 1024 and chunk.business_domain_id is not None
    assert {"embed", "auto-tag"} <= set(db.execute(select(AiCall.skill)).scalars())
    page = as_admin.get(f"/api/v1/library/items/{item['id']}/pages/1").json()
    assert "SIL 2" in page["text"]

    # Same file again in the same domain: skipped as a duplicate; unsupported type refused.
    again = upload(as_admin, [("copy.pdf", TMS_DOC), ("tool.exe", b"MZ" + b"\x00" * 300)])
    assert again["items"] == [] and len(again["rejected"]) == 2
    assert "duplicate" in again["rejected"][0]["reason"]


def test_zip_folder_ingest_versions_archive_and_outdated(as_admin: TestClient, gateway: FakeGateway) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Brochures/TMS.txt", "Terminal management system for truck loading.")
        z.writestr("Certificates/ISO.txt", "ISO 9001 certificate for the fictional company.")
        z.writestr("../evil.txt", "x")
    res = upload(as_admin, [("Corpus.zip", buf.getvalue())], folder="2026")
    folders = sorted(i["folder"] for i in res["items"])
    assert folders == ["2026/Corpus/Brochures", "2026/Corpus/Certificates"]
    assert [r["filename"] for r in res["rejected"]] == ["../evil.txt"]
    iso = next(i for i in res["items"] if "Certificates" in i["folder"])

    # New version: v2 current, v1 superseded and hidden from the default list.
    r = as_admin.post(
        f"/api/v1/library/items/{iso['id']}/versions",
        files={"file": ("ISO.txt", b"ISO 9001:2015 certificate, renewed.", "text/plain")},
    )
    assert r.status_code == 201 and r.json()["versionNo"] == 2
    listing = as_admin.get("/api/v1/library/items", params={"folder": "2026"}).json()
    assert listing["total"] == 2
    d = as_admin.get(f"/api/v1/library/items/{r.json()['id']}").json()
    assert [v["versionNo"] for v in d["versions"]] == [2, 1]

    # Approve, mark outdated, archive and restore (each audited).
    item_id = r.json()["id"]
    v = d["version"]
    assert (
        as_admin.patch(
            f"/api/v1/library/items/{item_id}", json={"approval": "approved"}, headers={"If-Match": str(v)}
        ).status_code
        == 200
    )
    out = as_admin.patch(f"/api/v1/library/items/{item_id}", json={"approval": "outdated"}).json()
    assert out["approval"] == "outdated"
    assert as_admin.post(f"/api/v1/library/items/{item_id}/archive").json()["archived"] is True
    assert as_admin.get("/api/v1/library/items", params={"folder": "2026"}).json()["total"] == 1
    assert as_admin.post(f"/api/v1/library/items/{item_id}/restore").json()["archived"] is False
    assert (
        as_admin.patch(f"/api/v1/library/items/{item_id}", json={"name": "x"}, headers={"If-Match": "1"}).status_code
        == 412
    )


def test_tags_edit_and_taxonomy_admin(as_admin: TestClient, gateway: FakeGateway, db: Session) -> None:
    item = upload(as_admin, [("t.txt", b"Refining industry tank gauging note.")])["items"][0]
    tax = {d["key"]: d for d in as_admin.get("/api/v1/library/taxonomy").json()}
    oil = next(v["id"] for v in tax["industry"]["values"] if v["value"] == "Oil & Gas")
    lng = next(v["id"] for v in tax["industry"]["values"] if v["value"] == "LNG")
    dcs = next(v["id"] for v in tax["product"]["values"] if v["value"] == "CENTUM VP")  # RSBM-only value
    r = as_admin.patch(f"/api/v1/library/items/{item['id']}", json={"tagValueIds": [oil, lng]})
    assert r.json()["code"] == "one_value_per_dimension"
    assert (
        as_admin.patch(f"/api/v1/library/items/{item['id']}", json={"tagValueIds": [dcs]}).json()["code"]
        == "invalid_tag"
    )
    tags = as_admin.patch(f"/api/v1/library/items/{item['id']}", json={"tagValueIds": [oil]}).json()["tags"]
    assert [(t["value"], t["source"]) for t in tags] == [("Oil & Gas", "human")]

    added = as_admin.post("/api/v1/library/taxonomy/industry/values", json={"value": "Mining", "domain": "DES"})
    assert added.status_code == 201
    mining = next(v for d in added.json() if d["key"] == "industry" for v in d["values"] if v["value"] == "Mining")
    assert mining["domainCode"] == "DES"
    off = as_admin.patch(f"/api/v1/library/taxonomy/values/{mining['id']}", json={"isActive": False}).json()
    assert not next(v for d in off if d["key"] == "industry" for v in d["values"] if v["value"] == "Mining")["isActive"]


def test_library_permissions_sharing_and_domain_isolation(
    app,
    as_admin: TestClient,
    gateway: FakeGateway,
    seeded: Seeded,
    db: Session,  # type: ignore[no-untyped-def]
) -> None:
    des_item = upload(as_admin, [("TMS.pdf", TMS_DOC)], approve=True)["items"][0]
    member = user_client(app, seeded.member.email)  # DES team member
    manager = user_client(app, seeded.manager.email)  # RSBM manager

    # Team member: sees DES content, can upload a draft, cannot approve, can edit own draft only.
    assert member.get(f"/api/v1/library/items/{des_item['id']}").status_code == 200
    own = upload(member, [("note.txt", b"Fictional terminal note.")])["items"][0]
    assert own["approval"] == "draft"
    assert upload(member, [("n2.txt", b"Another note.")], expect=403, approve=True)["code"] == "cannot_approve"
    assert (
        member.patch(f"/api/v1/library/items/{own['id']}", json={"approval": "approved"}).json()["code"]
        == "cannot_approve"
    )
    assert member.patch(f"/api/v1/library/items/{own['id']}", json={"notes": "mine"}).status_code == 200
    assert member.patch(f"/api/v1/library/items/{des_item['id']}", json={"notes": "x"}).json()["code"] == "cannot_edit"
    assert upload(member, [("r.txt", b"x")], expect=400, domain="RSBM")["code"] == "domain_not_allowed"

    # RSBM manager: DES item is not visible (404) and never returned by search.
    assert manager.get(f"/api/v1/library/items/{des_item['id']}").status_code == 404
    assert manager.post("/api/v1/library/search", json={"query": "terminal truck loading"}).json() == []
    assert manager.get("/api/v1/library/items").json()["total"] == 0

    # Share: Admin only, reason required; then visible to RSBM; unshare hides it again. Audited.
    assert (
        member.post(f"/api/v1/library/items/{des_item['id']}/share", json={"shared": True, "reason": "x"}).json()[
            "code"
        ]
        == "cannot_share"
    )
    assert as_admin.post(f"/api/v1/library/items/{des_item['id']}/share", json={"shared": True}).status_code == 422
    assert as_admin.post(
        f"/api/v1/library/items/{des_item['id']}/share", json={"shared": True, "reason": "Corporate brochure"}
    ).json()["isShared"]
    assert manager.get(f"/api/v1/library/items/{des_item['id']}").status_code == 200
    hits = manager.post("/api/v1/library/search", json={"query": "terminal truck loading"}).json()
    assert hits and hits[0]["isShared"] and hits[0]["domainCode"] == "DES"
    # Writing a SHARED item needs the share permission too (manager has manage_library but not in DES anyway).
    assert manager.patch(f"/api/v1/library/items/{des_item['id']}", json={"notes": "x"}).json()["code"] == "cannot_edit"
    as_admin.post(f"/api/v1/library/items/{des_item['id']}/share", json={"shared": False, "reason": "Back to DES"})
    assert manager.get(f"/api/v1/library/items/{des_item['id']}").status_code == 404
    actions = set(db.execute(select(AuditEvent.action)).scalars())
    assert {"library.share", "library.unshare", "library.upload"} <= actions


def test_search_ranks_relevant_content_and_respects_approval(as_admin: TestClient, gateway: FakeGateway) -> None:
    upload(as_admin, [("TMS.pdf", TMS_DOC)], approve=True)
    upload(as_admin, [("Blend.pdf", BLEND_DOC)], approve=True)
    draft = upload(as_admin, [("draft.txt", b"Truck loading bay draft notes about terminal loading.")])["items"][0]
    hits = as_admin.post("/api/v1/library/search", json={"query": "truck loading bays terminal"}).json()
    assert hits[0]["itemName"] in ("TMS", "draft")
    approved = as_admin.post(
        "/api/v1/library/search", json={"query": "truck loading bays terminal", "approvedOnly": True}
    ).json()
    assert draft["id"] not in {h["itemId"] for h in approved} and approved[0]["itemName"] == "TMS"
    assert (
        as_admin.post("/api/v1/library/search", json={"query": "ratio control gasoline"}).json()[0]["itemName"]
        == "Blend"
    )


def test_retrieval_recall_at_5_on_fictional_set(as_admin: TestClient, gateway: FakeGateway) -> None:
    """Retrieval eval (roadmap acceptance: recall@5 >= 0.8) on a small fictional Q -> passage set."""
    topics = {
        "SIL2": "Overfill protection loops are certified to SIL 2 according to IEC 61511.",
        "Redundancy": "Servers run in hot standby redundancy with automatic switchover in under one second.",
        "Training": "We deliver five days of operator training and three days of maintenance training.",
        "Warranty": "The warranty period is 24 months from site acceptance.",
        "Cyber": "The system is hardened according to IEC 62443 with role based access control.",
        "Arabic": "Operator screens are available in English and Arabic.",
        "SAP": "The terminal system interfaces with SAP ERP for orders and invoicing.",
        "Spares": "Recommended spare parts for two years of operation are listed per site.",
        "FAT": "Factory acceptance tests are witnessed by the customer before shipment.",
        "Weighbridge": "Weighbridges are integrated for truck weighing at entry and exit.",
    }
    for name, body in topics.items():
        upload(as_admin, [(f"{name}.txt", body.encode())], approve=True)
    queries = {
        "SIL2": "safety integrity level of overfill protection",
        "Redundancy": "redundant servers hot standby switchover",
        "Training": "operator training days",
        "Warranty": "warranty period after site acceptance",
        "Cyber": "IEC 62443 cyber security hardening",
        "Arabic": "screens in Arabic language",
        "SAP": "interface to SAP ERP",
        "Spares": "spare parts for two years",
        "FAT": "factory acceptance test witnessed",
        "Weighbridge": "truck weighing weighbridge integration",
    }
    found = 0
    for name, q in queries.items():
        hits = as_admin.post("/api/v1/library/search", json={"query": q, "k": 5}).json()
        found += name in [h["itemName"] for h in hits[:5]]
    assert found / len(queries) >= 0.8


def test_failed_embedding_marks_item_failed(as_admin: TestClient, gateway: FakeGateway) -> None:
    gateway.fail_embed = True
    item = upload(as_admin, [("t.txt", b"Some fictional text.")])["items"][0]
    d = as_admin.get(f"/api/v1/library/items/{item['id']}").json()
    assert d["indexStatus"] == "failed" and "loading" in d["indexError"]
    # Indexing waited out the outage first (1 attempt + 4 retries) before giving up.
    assert sum(1 for r in gateway.requests if r["path"] == "/v1/embed") == 5
    gateway.fail_embed = False
    assert as_admin.post(f"/api/v1/library/items/{item['id']}/reindex").json()["indexStatus"] == "indexed"


# ---------------------------------------------------------------------------------------------- drafting


def _tender_with_section(client: TestClient, types: list[str], name: str = "Overfill") -> tuple[str, str]:
    rfp = create_rfp(client, types=types)["rfp"]
    s = client.post(
        f"/api/v1/rfps/{rfp['id']}/sections",
        json={"name": name, "requirementText": "Overfill protection shall be SIL rated for truck loading bays."},
    ).json()
    return rfp["id"], s["id"]


def test_draft_cites_only_supplied_passages_flags_unsupported_and_records_guidelines(
    as_admin: TestClient, gateway: FakeGateway, db: Session
) -> None:
    upload(as_admin, [("TMS.pdf", TMS_DOC)], approve=True, proposalTypes=["DES-TMS"])
    rid, sid = _tender_with_section(as_admin, ["DES-TMS"])
    g = as_admin.put(f"/api/v1/rfps/{rid}/settings", json={"text": "Always mention the SIL level."}).json()
    assert g["version"] == 1
    d = as_admin.post(f"/api/v1/sections/{sid}/draft").json()
    assert d["section"]["status"] == "drafted"
    resp = d["responses"][0]
    assert resp["origin"] == "ai_draft" and resp["confidence"] == 77 and resp["guidelineVersion"] == 1
    assert resp["droppedCitations"] == 1  # "L99" was never supplied
    assert resp["unsupported"] == [1]  # the closing paragraph cites nothing
    assert [c["label"] for c in resp["citations"]] == ["L1"] and resp["citations"][0]["itemName"] == "TMS"
    req = next(r for r in gateway.requests if r.get("skill") == "rfp-generator")
    assert "<guidelines>\nAlways mention the SIL level.\n</guidelines>" in req["system"]
    assert req["tier"] == "heavy" and "[[L1]] TMS" in req["documents"][0]["text"]

    # Refine: new version, origin ai_refine, citations kept; history stays.
    d2 = as_admin.post(f"/api/v1/sections/{sid}/refine", json={"instruction": "Make it shorter"}).json()
    cur = next(r for r in d2["responses"] if r["isCurrent"])
    assert cur["origin"] == "ai_refine" and cur["versionNo"] == 2 and cur["refineInstruction"] == "Make it shorter"
    assert cur["body"].startswith("Refined.") and cur["citations"][0]["label"] == "L1"
    ref_req = [r for r in gateway.requests if r.get("skill") == "rfp-refine-response"][-1]
    assert "[[P1]] (cites: L1)" in ref_req["documents"][1]["text"] and ref_req["tier"] == "standard"

    # Approved answer regenerated -> needs re-approval.
    ap = as_admin.post(f"/api/v1/sections/{sid}/approve", json={})
    assert ap.status_code == 200, ap.text
    d3 = as_admin.post(f"/api/v1/sections/{sid}/draft").json()
    assert d3["section"]["status"] == "drafted" and d3["section"]["needsReapproval"]


def test_drafting_never_uses_other_domains_other_types_or_unapproved_content(
    as_admin: TestClient, gateway: FakeGateway, db: Session
) -> None:
    upload(as_admin, [("DCS.pdf", RSBM_DOC)], approve=True, domain="RSBM")  # other domain
    upload(as_admin, [("Blend.pdf", BLEND_DOC)], approve=True, proposalTypes=["DES-BLENDING"])  # other type
    upload(as_admin, [("draft.txt", b"Overfill protection SIL truck loading draft text.")])  # not approved
    outdated = upload(as_admin, [("old.txt", b"Overfill protection SIL loading bays old text.")], approve=True)[
        "items"
    ][0]
    as_admin.patch(f"/api/v1/library/items/{outdated['id']}", json={"approval": "outdated"})
    _rid, sid = _tender_with_section(as_admin, ["DES-TMS"])
    d = as_admin.post(f"/api/v1/sections/{sid}/draft").json()
    resp = d["responses"][0]
    sent = next(r for r in gateway.requests if r.get("skill") == "rfp-generator")["documents"][0]["text"]
    for forbidden in ("CENTUM", "Blend", "draft text", "old text"):
        assert forbidden not in sent
    assert resp["citations"] == [] and resp["gaps"]  # nothing allowed -> stated gap, no invented content
    assert as_admin.get(f"/api/v1/sections/{sid}/library-matches").json() == []

    # The same Blending content IS used for a Blending RFP.
    upload(as_admin, [("TMS.pdf", TMS_DOC)], approve=True, proposalTypes=["DES-TMS"])
    _rid2, sid2 = _tender_with_section(as_admin, ["DES-BLENDING"], name="Blend property control giveaway")
    db.execute(
        text("UPDATE sections SET requirement_text = 'Blend property control shall reduce giveaway.' WHERE id = :i"),
        {"i": sid2},
    )
    db.commit()
    as_admin.post(f"/api/v1/sections/{sid2}/draft")
    sent2 = [r for r in gateway.requests if r.get("skill") == "rfp-generator"][-1]["documents"][0]["text"]
    assert "Blend" in sent2 and "terminal management" not in sent2


def test_library_matches_seed_and_publish(as_admin: TestClient, gateway: FakeGateway, db: Session) -> None:
    upload(as_admin, [("TMS.pdf", TMS_DOC)], approve=True)
    rid, sid = _tender_with_section(as_admin, ["DES-TMS"])
    matches = as_admin.get(f"/api/v1/sections/{sid}/library-matches", params={"k": 3}).json()
    assert matches and matches[0]["itemName"] == "TMS"
    d = as_admin.post(f"/api/v1/sections/{sid}/responses/from-library", json={"chunkId": matches[0]["chunkId"]}).json()
    cur = d["responses"][0]
    assert cur["origin"] == "library_seed" and cur["citations"][0]["itemName"] == "TMS" and cur["unsupported"] == []

    # Publish needs an approved answer; lands as a library draft answer, indexed, typed like the RFP.
    assert as_admin.post(f"/api/v1/sections/{sid}/publish", json={}).json()["code"] == "not_approved"
    as_admin.post(f"/api/v1/sections/{sid}/approve", json={})
    pub = as_admin.post(f"/api/v1/sections/{sid}/publish", json={"name": "Overfill answer"}).json()
    assert pub["kind"] == "answer" and pub["approval"] == "draft" and pub["indexStatus"] == "indexed"
    assert [t["code"] for t in pub["proposalTypes"]] == ["DES-TMS"]
    item = db.get(LibraryItem, pub["id"])
    assert item is not None and item.source == "rfp_publish" and str(item.source_rfp_id) == rid


def test_bulk_draft_runs_and_pauses(as_admin: TestClient, gateway: FakeGateway, db: Session) -> None:
    upload(as_admin, [("TMS.pdf", TMS_DOC)], approve=True)
    rid, sid1 = _tender_with_section(as_admin, ["DES-TMS"])
    sid2 = as_admin.post(
        f"/api/v1/rfps/{rid}/sections", json={"name": "Loading", "requirementText": "Truck loading."}
    ).json()["id"]
    run = as_admin.post(f"/api/v1/rfps/{rid}/bulk-draft", json={}).json()
    assert run["status"] == "done" and (run["total"], run["done"], run["failed"]) == (2, 2, 0)
    latest = as_admin.get(f"/api/v1/rfps/{rid}/bulk-draft/latest").json()
    assert latest["status"] == "done" and latest["done"] == 2
    for sid in (sid1, sid2):
        assert as_admin.get(f"/api/v1/sections/{sid}").json()["section"]["status"] == "drafted"
    assert as_admin.post(f"/api/v1/rfps/{rid}/bulk-draft", json={}).json()["code"] == "nothing_to_draft"
    assert as_admin.post(f"/api/v1/rfps/{rid}/bulk-draft/{latest['id']}/pause").json()["code"] == "invalid_run_state"

    # Pause / resume on a run that is still going (set up directly), then resume finishes it.
    sid3 = as_admin.post(
        f"/api/v1/rfps/{rid}/sections", json={"name": "Bays", "requirementText": "Loading bays."}
    ).json()["id"]
    from yrfp.models import DraftRun, Section

    run_row = DraftRun(
        rfp_id=rid, section_ids=[sid3], created_by=db.execute(text("select id from users limit 1")).scalar()
    )
    db.add(run_row)
    db.execute(text("UPDATE sections SET status = 'queued' WHERE id = :i"), {"i": sid3})
    db.commit()
    paused = as_admin.post(f"/api/v1/rfps/{rid}/bulk-draft/{run_row.id}/pause").json()
    assert paused["status"] == "paused"
    db.expire_all()
    assert db.get(Section, sid3).status == "pending"  # type: ignore[union-attr]
    resumed = as_admin.post(f"/api/v1/rfps/{rid}/bulk-draft/{run_row.id}/resume").json()
    assert resumed["status"] == "done" and resumed["done"] == 1


def test_draft_failure_is_shown_and_status_restored(as_admin: TestClient, gateway: FakeGateway) -> None:
    upload(as_admin, [("TMS.pdf", TMS_DOC)], approve=True)
    _rid, sid = _tender_with_section(as_admin, ["DES-TMS"])
    gateway.fail_draft = True
    d = as_admin.post(f"/api/v1/sections/{sid}/draft").json()
    s = as_admin.get(f"/api/v1/sections/{sid}").json()["section"]
    assert (
        d["section"]["status"] in ("queued", "failed", "pending")
        and s["status"] == "pending"
        and "provider error" in s["draftError"]
    )
    assert (
        as_admin.post(f"/api/v1/sections/{sid}/refine", json={"instruction": "shorter"}).json()["code"]
        == "nothing_to_refine"
    )


def test_drafting_permissions(app, as_admin: TestClient, gateway: FakeGateway, seeded: Seeded, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    rid, sid = _tender_with_section(as_admin, ["DES-TMS"])
    as_admin.put(f"/api/v1/rfps/{rid}/members", json={"userId": str(seeded.member.id), "role": "reviewer"})
    member = user_client(app, seeded.member.email)
    assert member.post(f"/api/v1/sections/{sid}/draft").json()["code"] == "not_assigned"
    assert member.post(f"/api/v1/rfps/{rid}/bulk-draft", json={}).json()["code"] == "not_rfp_manager"
    assert member.put(f"/api/v1/rfps/{rid}/settings", json={"text": "x"}).json()["code"] == "not_rfp_manager"
    assert member.get(f"/api/v1/rfps/{rid}/settings").status_code == 200
    manager = user_client(app, seeded.manager.email)
    assert manager.post(f"/api/v1/sections/{sid}/draft").status_code == 404
    monkeypatch.setattr(get_settings(), "ai_enabled", False)
    assert as_admin.post(f"/api/v1/sections/{sid}/draft").json()["code"] == "ai_disabled"


# ---------------------------------------------------------------------------------------------- guidelines


def test_guidelines_limit_and_domain_default_for_new_rfps_only(as_admin: TestClient, gateway: FakeGateway) -> None:
    old = create_rfp(as_admin, types=["DES-TMS"])["rfp"]
    r = as_admin.put("/api/v1/library/guidelines/DES", json={"text": "Use British English."})
    assert r.status_code == 200 and r.json()["version"] == 1
    new = create_rfp(as_admin, types=["DES-TMS"])["rfp"]
    assert as_admin.get(f"/api/v1/rfps/{new['id']}/settings").json()["text"] == "Use British English."
    assert as_admin.get(f"/api/v1/rfps/{new['id']}/settings").json()["source"] == "domain_default"
    assert as_admin.get(f"/api/v1/rfps/{old['id']}/settings").json()["text"] == ""
    assert as_admin.put(f"/api/v1/rfps/{new['id']}/settings", json={"text": "x" * 2001}).status_code == 422
    rsbm = create_rfp(as_admin, types=["RSBM"])["rfp"]
    assert as_admin.get(f"/api/v1/rfps/{rsbm['id']}/settings").json()["text"] == ""


# ---------------------------------------------------------------------------------------------- schema guards


def _walk(schema: Any) -> Iterator[dict[str, Any]]:
    if isinstance(schema, dict):
        yield schema
        for v in schema.values():
            yield from _walk(v)
    elif isinstance(schema, list):
        for v in schema:
            yield from _walk(v)


@pytest.mark.parametrize("which", ["draft", "tags"])
def test_phase5_schemas_stay_within_anthropic_grammar_limits(which: str) -> None:
    from yrfp.drafting.service import DRAFT_SCHEMA
    from yrfp.library.ingest import tag_schema

    schema = (
        DRAFT_SCHEMA if which == "draft" else tag_schema({"industry": {"Oil & Gas": None, "LNG": None}}, ["DES-TMS"])
    )  # type: ignore[dict-item]
    nodes = list(_walk(schema))
    assert not [n for n in nodes if isinstance(n.get("type"), list) or {"anyOf", "oneOf", "$ref"} & set(n)]
    objects = [n for n in nodes if n.get("type") == "object"]
    assert all(set(n["required"]) == set(n["properties"]) and n["additionalProperties"] is False for n in objects)
    assert not [n for n in nodes if {"minimum", "maximum", "pattern", "format"} & set(n)]


def test_chunking_keeps_pages_and_overlap() -> None:
    from yrfp.library.ingest import CHUNK_CHARS, chunk_pages

    paras = "\n\n".join(f"Paragraph {i} " + "word " * 120 for i in range(20))
    chunks = chunk_pages([(1, "Intro", paras[: len(paras) // 2]), (2, None, paras[len(paras) // 2 :])])
    assert len(chunks) >= 2 and all(len(c.text) <= CHUNK_CHARS + 800 for c in chunks)
    assert chunks[0].page_from == 1 and chunks[-1].page_to == 2 and chunks[0].heading == "Intro"
    assert chunks[1].text[:100] in chunks[0].text  # overlap carried over


def test_unrelated_member_cannot_see_rfp_drafting(
    app, as_admin: TestClient, gateway: FakeGateway, seeded: Seeded, db: Session
) -> None:  # type: ignore[no-untyped-def]
    rid, sid = _tender_with_section(as_admin, ["DES-TMS"])
    other = _make_user(db, seeded.tenant_id, "des2@example.com", "Dee Two", "team_member", [seeded.des_id])
    db.commit()
    c = user_client(app, other.email)
    for path in (
        f"/api/v1/sections/{sid}/library-matches",
        f"/api/v1/rfps/{rid}/settings",
        f"/api/v1/rfps/{rid}/bulk-draft/latest",
    ):
        assert c.get(path).status_code == 404


# ---------------------------------------------------------------------------------------------- real-corpus formats


def test_email_html_image_and_archive_cases(as_admin: TestClient, gateway: FakeGateway, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Formats found in the Yokogawa training packs: e-mails (body + attachments), web pages, scanned images;
    plus the archive safety checks."""
    from tests.factories import eml_with_attachment
    from yrfp.ingestion import tools
    from yrfp.ingestion.unpack import Member, UnpackResult
    from yrfp.library import ingest
    from yrfp.library import service as lib_service

    # .eml: the message body is an item; the attachment is its own item in a sub-folder named after the message.
    res = upload(as_admin, [("Clarification 2.eml", eml_with_attachment())], folder="TQ")
    by_name = {i["name"]: i for i in res["items"]}
    assert set(by_name) == {"Clarification 2", "Addendum 2"} and res["rejected"] == []
    assert by_name["Addendum 2"]["folder"] == "TQ/Clarification 2"
    body = as_admin.get(f"/api/v1/library/items/{by_name['Clarification 2']['id']}/pages/1").json()["text"]
    assert "revised submission deadline" in body and "Tender clarification No. 2" in body
    att = as_admin.get(f"/api/v1/library/items/{by_name['Addendum 2']['id']}").json()
    assert att["indexStatus"] == "indexed"

    # .msg (Outlook, read with olefile; a stand-in result here, the real parser is tested in test_ingestion).
    fake = UnpackResult(
        members=[
            Member("Query list.txt", b"Q1: confirm SIL 2 overfill protection."),
            Member("inner.zip", b"PK"),
            Member("image005.jpg", bytes([0xFF, 0xD8, 0xFF]) + bytes(2000)),
        ],
        skipped=[{"name": "fwd.msg", "reason": "embedded message or link (not extracted)"}],
        body_text="Subject: Re: Sitra terminal TAS\n\nPlease find our replies attached.",
    )
    monkeypatch.setattr(lib_service, "unpack_msg", lambda _s: fake)
    monkeypatch.setattr(ingest, "unpack_msg", lambda _s: fake)
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600
    res = upload(as_admin, [("RE_ Sitra Marketing Terminal TAS.msg", ole)])
    assert sorted(i["name"] for i in res["items"]) == ["Query list", "RE_ Sitra Marketing Terminal TAS"]
    reasons = {r["filename"]: r["reason"] for r in res["rejected"]}
    assert "upload them separately" in reasons["inner.zip"] and "embedded message" in reasons["fwd.msg"]
    assert "logo or signature" in reasons["image005.jpg"]
    msg_item = next(i for i in res["items"] if i["name"].startswith("RE_"))
    page = as_admin.get(f"/api/v1/library/items/{msg_item['id']}/pages/1").json()["text"]
    assert "replies attached" in page

    # .html: visible text only (script and style dropped).
    html = b"<html><head><style>p{color:red}</style><script>alert('x')</script></head><body><h1>VisaOM</h1>"
    html += b"<p>Movement monitoring for tank farms &amp; pipelines.</p></body></html>"
    item = upload(as_admin, [("VisaOM page.html", html)])["items"][0]
    text_ = as_admin.get(f"/api/v1/library/items/{item['id']}/pages/1").json()["text"]
    assert "Movement monitoring for tank farms & pipelines." in text_ and "alert" not in text_ and "color" not in text_

    # Images: read with OCR; without OCR on the server the item fails with a clear reason (never silently empty).
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 200
    monkeypatch.setattr(tools, "tool_available", lambda _c: False)
    no_ocr = upload(as_admin, [("loading bay photo.png", png)])["items"][0]
    d = as_admin.get(f"/api/v1/library/items/{no_ocr['id']}").json()
    assert d["indexStatus"] == "failed" and "OCR" in d["indexError"]
    monkeypatch.setattr(tools, "tool_available", lambda _c: True)
    monkeypatch.setattr(tools, "ocr_png", lambda _b, _s: "Loading arm data plate: SIL 2 certified overfill sensor.")
    jpg = b"\xff\xd8\xff\xe0" + b"\x01" * 300
    scan = upload(as_admin, [("data plate.JPG", jpg)])["items"][0]
    d = as_admin.get(f"/api/v1/library/items/{scan['id']}").json()
    assert d["indexStatus"] == "indexed" and d["fileType"] == "jpg"
    # A file that only claims to be an image is refused (content check, not the extension).
    fake_img = upload(as_admin, [("evil.jpg", b"MZ" + b"\x00" * 100)])
    assert fake_img["items"] == [] and "not a valid .jpg image" in fake_img["rejected"][0]["reason"]

    # Still refused: macro-enabled workbooks, Visio, executables, Windows thumbnail caches.
    xlsm = io.BytesIO()
    with zipfile.ZipFile(xlsm, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", "<workbook/>")
        z.writestr("xl/vbaProject.bin", b"\x00")
    refused = upload(
        as_admin, [("macro.xlsm", xlsm.getvalue()), ("diagram.vsd", b"\xd0\xcf\x11\xe0"), ("Thumbs.db", b"\x00")]
    )
    assert refused["items"] == [] and len(refused["rejected"]) == 3

    # ZIP safety: a decompression bomb is refused as a whole; encrypted members are skipped.
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("big.txt", "A" * 2_000_000)
    r = upload(as_admin, [("bomb.zip", bomb.getvalue())])
    assert r["items"] == [] and "decompression bomb" in r["rejected"][0]["reason"]


def test_library_indexing_has_its_own_queue() -> None:
    """Bulk library loads run on the "library" queue so RFP work (ingestion, extraction, drafting) is not blocked."""
    from yrfp.worker.celery_app import celery_app

    router = celery_app.amqp.router
    assert router.route({}, "yrfp.worker.tasks.index_library_item")["queue"].name == "library"
    for task in ("yrfp.worker.tasks.draft_section", "yrfp.worker.tasks.bulk_draft", "yrfp.worker.tasks.render_export"):
        assert router.route({}, task)["queue"].name == "interactive"  # short jobs: never behind a long extraction
    for task in ("yrfp.worker.tasks.extract_requirements", "yrfp.worker.tasks.ingest_rfp"):
        assert router.route({}, task)["queue"].name == "default"


def test_folder_tree_and_folder_search(
    app, as_admin: TestClient, gateway: FakeGateway, seeded: Seeded, db: Session
) -> None:  # type: ignore[no-untyped-def]
    """A bulk-loaded pack can be found by folder: tree with counts, folder filter, name search over folder paths."""
    rel = ["03. Pavlodar/AMB-14 Blending proposal.txt", "03. Pavlodar/TQ/MR for Blending.txt", "04. Taneco/AMB-15.txt"]
    res = upload(
        as_admin,
        [(r.split("/")[-1], f"Gasoline blending content {i}".encode()) for i, r in enumerate(rel)],
        folder="Training Pack DES/Blending - Training",
        relativePaths=rel,
    )
    assert len(res["items"]) == 3
    upload(as_admin, [("other.txt", b"Unrelated terminal note.")], folder="Training Pack DES/TMS - Training")
    upload(as_admin, [("dcs.txt", b"CENTUM VP note.")], domain="RSBM", folder="Training Pack RSBM")
    tree = {f["path"]: f["count"] for f in as_admin.get("/api/v1/library/folders").json()}
    assert tree["Training Pack DES"] == 4 and tree["Training Pack DES/Blending - Training"] == 3
    assert tree["Training Pack DES/Blending - Training/03. Pavlodar"] == 2
    assert tree["Training Pack DES/Blending - Training/03. Pavlodar/TQ"] == 1
    listed = as_admin.get("/api/v1/library/items", params={"folder": "Training Pack DES/Blending - Training"}).json()
    assert listed["total"] == 3
    # The folder filter is a path prefix on whole folder names ("Training Pack D" matches nothing) ...
    assert as_admin.get("/api/v1/library/items", params={"folder": "Training Pack D"}).json()["total"] == 0
    # ... and the name search also matches folder paths, with LIKE wildcards taken literally.
    assert as_admin.get("/api/v1/library/items", params={"q": "Blending - Training"}).json()["total"] == 3
    assert as_admin.get("/api/v1/library/items", params={"q": "%"}).json()["total"] == 0
    # A DES-only user never sees RSBM folders.
    _make_user(db, seeded.tenant_id, "des.only@example.com", "Des Only", "team_member", [seeded.des_id])
    db.commit()
    des = user_client(app, "des.only@example.com")
    des_tree = {f["path"] for f in des.get("/api/v1/library/folders").json()}
    assert "Training Pack RSBM" not in des_tree and "Training Pack DES" in des_tree


def test_bulk_uploads_use_the_bulk_queue(as_admin: TestClient, gateway: FakeGateway, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Import-script loads are indexed on "library-bulk"; browser uploads stay on "library" (served in turn), so a
    single new upload is not stuck behind thousands of bulk-loaded files."""
    from yrfp.worker import tasks

    sent: list[str | None] = []
    monkeypatch.setattr(tasks.index_library_item, "delay", lambda job_id: sent.append(None))
    monkeypatch.setattr(tasks.index_library_item, "apply_async", lambda args, queue=None: sent.append(queue))
    upload(as_admin, [("one.txt", b"Interactive upload of a brochure.")])
    upload(as_admin, [("bulk1.txt", b"Bulk file one."), ("bulk2.txt", b"Bulk file two.")], bulk=True)
    assert sent == [None, "library-bulk", "library-bulk"]


def test_requeue_moves_queued_jobs_and_resets_stale_running(
    as_admin: TestClient, gateway: FakeGateway, db: Session, monkeypatch, capsys
) -> None:  # type: ignore[no-untyped-def]
    """Maintenance command: queued library jobs go to the bulk queue; jobs left "running" by a stopped worker are
    reset (otherwise the task would skip them forever and the item would stay "processing")."""
    import sys
    import uuid
    from datetime import timedelta

    from yrfp.core.db import utcnow
    from yrfp.library import requeue
    from yrfp.models import Job
    from yrfp.worker import tasks

    item = upload(as_admin, [("stuck.txt", b"Item whose worker was stopped.")])["items"][0]
    job = db.execute(select(Job).where(Job.type == "library_index").order_by(Job.created_at.desc())).scalars().first()
    assert job is not None
    job.status, job.started_at = "running", utcnow() - timedelta(hours=2)
    row = db.get(LibraryItem, uuid.UUID(item["id"]))
    assert row is not None
    row.index_status = "processing"
    db.commit()
    # A draft and an approved item still waiting: the approved one must be indexed first.
    draft = upload(as_admin, [("draft.txt", b"Buyer specification, draft.")])["items"][0]
    appr = upload(as_admin, [("approved.txt", b"Our approved proposal.")], approve=True)["items"][0]
    for j in db.execute(select(Job).where(Job.type == "library_index", Job.id != job.id)).scalars():
        j.status = "queued"
    db.commit()
    jobs_by_item = {
        str(j.payload["item_id"]): str(j.id)
        for j in db.execute(select(Job).where(Job.type == "library_index")).scalars()
    }
    purged: list[str] = []

    class _Chan:
        def queue_purge(self, name: str) -> int:
            purged.append(name)
            return 0

    class _Conn:
        default_channel = _Chan()

        def __enter__(self) -> _Conn:
            return self

        def __exit__(self, *a: object) -> None: ...

    from yrfp.worker.celery_app import celery_app

    monkeypatch.setattr(celery_app, "connection_for_write", lambda: _Conn())
    sent: list[tuple[str, str | None]] = []
    monkeypatch.setattr(tasks.index_library_item, "apply_async", lambda args, queue=None: sent.append((args[0], queue)))
    monkeypatch.setattr(sys, "argv", ["requeue", "--reset-running", "30"])
    requeue.main()
    assert "reset 1 stale running job(s)" in capsys.readouterr().out
    assert purged == ["library-bulk"]  # the queue is rebuilt, never duplicated
    order = [jid for jid, _ in sent]
    assert all(q == "library-bulk" for _, q in sent) and str(job.id) in order
    assert order.index(jobs_by_item[appr["id"]]) < order.index(jobs_by_item[draft["id"]])
    db.expire_all()
    assert db.get(LibraryItem, row.id).index_status == "pending"  # type: ignore[union-attr]


def test_retry_failed_requeues_items_indexed_while_ai_was_off(
    as_admin: TestClient, gateway: FakeGateway, db: Session, monkeypatch, capsys
) -> None:  # type: ignore[no-untyped-def]
    """A restored backup on a server that started with AI off marks queued items failed ("AI features are switched
    off"). Once AI is on, --retry-failed must index them again; a file that really cannot be read stays failed."""
    import sys
    import uuid

    from yrfp.library import requeue
    from yrfp.worker import tasks
    from yrfp.worker.celery_app import celery_app

    off = upload(as_admin, [("off.txt", b"Indexed while AI was off.")])["items"][0]
    bad = upload(as_admin, [("bad.txt", b"Really unreadable.")])["items"][0]
    for iid, err in ((off["id"], "AI features are switched off for this deployment."),
                     (bad["id"], "No text could be read from this file.")):  # fmt: skip
        row = db.get(LibraryItem, uuid.UUID(iid))
        assert row is not None
        row.index_status, row.index_error = "failed", err
    db.commit()

    class _Conn:
        class default_channel:  # mimics kombu's attribute
            @staticmethod
            def queue_purge(name: str) -> int:
                return 0

        def __enter__(self) -> _Conn:
            return self

        def __exit__(self, *a: object) -> None: ...

    monkeypatch.setattr(celery_app, "connection_for_write", lambda: _Conn())
    monkeypatch.setattr(tasks.index_library_item, "apply_async", lambda args, queue=None: None)
    monkeypatch.setattr(sys, "argv", ["requeue", "--retry-failed"])
    requeue.main()
    assert "re-indexing 1 failed item(s)" in capsys.readouterr().out
    db.expire_all()
    assert db.get(LibraryItem, uuid.UUID(off["id"])).index_status == "pending"  # type: ignore[union-attr]
    assert db.get(LibraryItem, uuid.UUID(bad["id"])).index_status == "failed"  # type: ignore[union-attr]


def test_reupload_of_archived_file_is_a_clear_rejection_not_a_failed_batch(
    as_admin: TestClient, gateway: FakeGateway
) -> None:
    """Archived items still hold their file hash (unique key): the same file again is skipped with a reason, and the
    other files of the batch are still added."""
    item = upload(as_admin, [("old.txt", b"Fictional procedure, revision A.")])["items"][0]
    assert as_admin.post(f"/api/v1/library/items/{item['id']}/archive").status_code == 200
    res = upload(as_admin, [("old again.txt", b"Fictional procedure, revision A."), ("new.txt", b"Another file.")])
    assert [i["name"] for i in res["items"]] == ["new"]
    assert "archived" in res["rejected"][0]["reason"]


def test_very_long_heading_is_indexed(as_admin: TestClient, gateway: FakeGateway) -> None:
    """A heading longer than the page-label column (seen in Vietnamese specifications) must not fail indexing."""
    import docx

    d = docx.Document()
    d.add_heading("TIỂU MỤC 72090 - HỆ THỐNG ĐIỆN THOẠI IP " * 12, level=1)
    d.add_paragraph("Yêu cầu chung: hệ thống điện thoại IP cho nhà ga.")
    buf = io.BytesIO()
    d.save(buf)
    item = upload(as_admin, [("SPC_72090 - TOIP.docx", buf.getvalue())])["items"][0]
    detail = as_admin.get(f"/api/v1/library/items/{item['id']}").json()
    assert detail["indexStatus"] == "indexed", detail["indexError"]


def test_daily_ai_budget_stops_billed_calls(
    as_admin: TestClient, gateway: FakeGateway, db: Session, seeded: Seeded, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    """Once today's metered AI cost reaches the cap, AI calls are refused with a clear message (no call is sent)."""
    from decimal import Decimal

    settings = get_settings()
    monkeypatch.setattr(settings, "ai_daily_budget_usd", 1.0)
    db.add(
        AiCall(tenant_id=seeded.tenant_id, skill="rfp-generator", tier="heavy", status="ok", cost_usd=Decimal("1.2"))
    )
    db.commit()
    rfp = create_rfp(as_admin, types=["DES-TMS"])["rfp"]
    sid = as_admin.post(
        f"/api/v1/rfps/{rfp['id']}/sections", json={"name": "S", "requirementText": "Shall be SIL 2."}
    ).json()["id"]
    before = len([r for r in gateway.requests if r["path"] == "/v1/complete"])
    d = as_admin.post(f"/api/v1/sections/{sid}/draft").json()
    assert "daily AI budget" in (d.get("detail") or d["section"].get("draftError") or "")
    assert len([r for r in gateway.requests if r["path"] == "/v1/complete"]) == before


def test_keyword_tagging_uses_vocabulary_and_type_names_only() -> None:
    """D-095: deterministic tagging for bulk loads (no AI call)."""
    from types import SimpleNamespace

    from yrfp.library.ingest import keyword_tags

    vocab = {"industry": {"Oil & Gas": None, "Chemicals": None}, "contentType": {"Brochure": None, "Manual": None}}
    types = [SimpleNamespace(code="DES-TMS", name="TMS"), SimpleNamespace(code="DES-BLENDING", name="Blending")]
    text = "Terminal TMS brochure for oil & gas terminals. The TMS controls loading. Brochure."
    data = keyword_tags(text, vocab, types)  # type: ignore[arg-type]
    assert data == {"industry": "Oil & Gas", "contentType": "Brochure", "proposalTypes": ["DES-TMS"]}
    assert keyword_tags("nothing relevant", vocab, types)["industry"] == "none"  # type: ignore[arg-type]


def test_bulk_draft_shows_why_and_survives_a_worker_restart(
    as_admin: TestClient, gateway: FakeGateway, db: Session
) -> None:
    """The progress bar carries the latest failure reason; a run whose worker stopped carries on when the task is
    delivered again (job already "running"), instead of staying stuck."""
    from yrfp.models import DraftRun, Job
    from yrfp.worker import tasks

    upload(as_admin, [("TMS.pdf", TMS_DOC)], approve=True)
    rid, _sid1 = _tender_with_section(as_admin, ["DES-TMS"])
    gateway.fail_draft = True
    run = as_admin.post(f"/api/v1/rfps/{rid}/bulk-draft", json={}).json()
    assert run["failed"] == 1 and "provider error" in (run["lastError"] or "")
    gateway.fail_draft = False

    sid2 = as_admin.post(
        f"/api/v1/rfps/{rid}/sections", json={"name": "Loading", "requirementText": "Truck loading."}
    ).json()["id"]
    user_id = db.execute(text("select id from users limit 1")).scalar()
    run_row = DraftRun(rfp_id=rid, section_ids=[sid2], created_by=user_id)
    db.add(run_row)
    db.flush()
    domains = [str(d) for d in db.execute(text("select id from business_domains")).scalars()]
    job = Job(
        tenant_id=db.execute(text("select tenant_id from users limit 1")).scalar(),
        type="bulk_draft",
        status="running",  # its worker was lost mid-run
        payload={"run_id": str(run_row.id), "domains": domains},
        created_by=user_id,
    )
    db.add(job)
    db.commit()
    tasks.bulk_draft(str(job.id))
    db.expire_all()
    assert db.get(DraftRun, run_row.id).status == "done"  # type: ignore[union-attr]
    assert as_admin.get(f"/api/v1/sections/{sid2}").json()["section"]["status"] == "drafted"


def test_stalled_bulk_draft_can_be_cancelled_or_resumed(
    as_admin: TestClient, gateway: FakeGateway, db: Session
) -> None:
    """A run with no progress for 15 minutes (its worker was lost) is shown as stalled; Cancel ends it and frees its
    sections so a fresh "Draft all" can start; Resume carries it on with a new worker task."""
    from yrfp.models import DraftRun

    upload(as_admin, [("TMS.pdf", TMS_DOC)], approve=True)
    rid, sid = _tender_with_section(as_admin, ["DES-TMS"])
    user_id = db.execute(text("select id from users limit 1")).scalar()

    def stuck_run() -> DraftRun:
        run = DraftRun(rfp_id=rid, section_ids=[sid], created_by=user_id)
        db.add(run)
        db.execute(text("update sections set status = 'generating' where id = :s"), {"s": sid})
        db.flush()
        db.execute(text("update draft_runs set updated_at = now() - interval '1 hour' where id = :r"), {"r": run.id})
        db.commit()
        return run

    run = stuck_run()
    latest = as_admin.get(f"/api/v1/rfps/{rid}/bulk-draft/latest").json()
    assert latest["status"] == "running" and latest["stalled"] is True
    assert as_admin.post(f"/api/v1/rfps/{rid}/bulk-draft", json={}).status_code == 409  # still blocks a new run

    out = as_admin.post(f"/api/v1/rfps/{rid}/bulk-draft/{run.id}/cancel").json()
    assert out["status"] == "cancelled" and out["stalled"] is False
    assert as_admin.get(f"/api/v1/sections/{sid}").json()["section"]["status"] == "pending"
    fresh = as_admin.post(f"/api/v1/rfps/{rid}/bulk-draft", json={})
    assert fresh.status_code == 202 and fresh.json()["status"] == "done"

    # A run that is live (recent progress) cannot be resumed twice; a stalled one can.
    db.execute(text("update sections set status = 'pending' where id = :s"), {"s": sid})
    db.commit()
    run2 = stuck_run()
    db.execute(text("update sections set status = 'queued' where id = :s"), {"s": sid})
    db.commit()
    resumed = as_admin.post(f"/api/v1/rfps/{rid}/bulk-draft/{run2.id}/resume")
    assert resumed.status_code == 200
    db.expire_all()
    assert db.get(DraftRun, run2.id).status == "done"  # type: ignore[union-attr]
    assert as_admin.post(f"/api/v1/rfps/{rid}/bulk-draft/{run2.id}/cancel").status_code == 409


def test_bulk_draft_pauses_when_the_ai_account_is_out_of_credit(
    as_admin: TestClient, gateway: FakeGateway, db: Session
) -> None:
    """An account-wide failure (no credit) pauses the run with the reason instead of failing every section; after a
    top-up, Resume drafts the sections that were waiting."""
    upload(as_admin, [("TMS.pdf", TMS_DOC)], approve=True)
    rid, sid = _tender_with_section(as_admin, ["DES-TMS"])
    as_admin.post(f"/api/v1/rfps/{rid}/sections", json={"name": "Loading", "requirementText": "Truck loading."})
    gateway.fail_draft = "no_credit"
    run = as_admin.post(f"/api/v1/rfps/{rid}/bulk-draft", json={}).json()
    assert run["status"] == "paused" and run["failed"] == 0 and run["done"] == 0
    assert "out of credit" in (run["lastError"] or "")
    assert as_admin.get(f"/api/v1/sections/{sid}").json()["section"]["status"] == "pending"

    gateway.fail_draft = False  # credit topped up
    as_admin.post(f"/api/v1/rfps/{rid}/bulk-draft/{run['id']}/resume")
    latest = as_admin.get(f"/api/v1/rfps/{rid}/bulk-draft/latest").json()
    assert latest["status"] == "done" and latest["done"] == latest["total"] and latest["failed"] == 0
