"""Phase 8: RFP chat — threads, history, cited answers, deterministic tools, access control, no leakage across RFPs
or domains, and a retrieval evaluation on a fictional tender. Fictional data only."""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.conftest import Seeded, _make_user
from tests.factories import create_rfp, text_pdf
from tests.test_library import TMS_DOC, FakeGateway, gateway, upload, user_client  # noqa: F401 - fixture
from yrfp.chat import retrieval, tools
from yrfp.models import User

TENDER = text_pdf(
    [
        "Section 1 Instructions to bidders\nBids shall be submitted before 15 March 2027 at 12:00 local time."
        "\nClarification questions are accepted until 1 March 2027.",
        "Section 2 Scope of work\nThe contractor shall supply a terminal automation system for eight truck loading "
        "bays with RFID access control and automatic weighbridge integration.",
        "Section 3 Safety\nThe overfill protection system shall be certified to SIL 2 according to IEC 61511.",
        "Section 4 Training\nThe contractor shall provide operator training for twelve operators at site.",
        "Section 5 Warranty\nA warranty period of twenty four months after final acceptance is required.",
        "Section 6 Spare parts\nCommissioning spares and two years of operational spare parts shall be quoted.",
        "Section 7 Cybersecurity\nThe system shall be designed according to IEC 62443 with security zones.",
        "Section 8 Documentation\nAs-built drawings and operation manuals shall be delivered in English.",
    ]
)
OTHER_TENDER = text_pdf(["Confidential other tender\nThe flare stack ignition system shall use zebra protocol."])


class ChatGateway(FakeGateway):
    """Answers the chat skill: one paragraph citing the first RFP page, one the first library passage (plus an
    invalid label), one without a source. ``found`` false when asked to."""

    def __init__(self) -> None:
        super().__init__()
        self.not_found = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path != "/v1/complete" or body.get("skill") != "chat":
            return super().handler(request)
        self.requests.append({**body, "path": request.url.path})
        docs = {d["label"]: d["text"] for d in body.get("documents", [])}
        paras: list[dict[str, Any]] = []
        p = re.findall(r"\[\[(P\d+)\]\]", docs.get("RFP", ""))
        q = re.findall(r"\[\[(Q\d+)\]\]", docs.get("REQ", ""))
        lib = re.findall(r"\[\[(L\d+)\]\]", docs.get("LIB", ""))
        if p:
            paras.append({"text": "The tender asks for this.", "citations": [p[0]]})
        if q:
            paras.append({"text": "It is a listed requirement.", "citations": [q[0]]})
        if lib:
            paras.append({"text": "We can offer this.", "citations": [lib[0], "L99"]})
        paras.append({"text": "An unsupported remark.", "citations": []})
        data = {"paragraphs": paras, "found": True}
        if self.not_found:
            data = {"paragraphs": [{"text": "The sources do not say.", "citations": []}], "found": False}
        return httpx.Response(
            200,
            json={
                "requestId": "c",
                "provider": "mock",
                "model": "mock/claude-sonnet-5-5",
                "tier": "standard",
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
def chat_gw(gateway: FakeGateway, monkeypatch) -> ChatGateway:  # type: ignore[no-untyped-def]  # noqa: F811
    from yrfp.ai import client as ai_client
    from yrfp.core.config import get_settings

    fake = ChatGateway()
    ai_client.set_ai_client(
        ai_client.GatewayClient(
            get_settings(),
            http=httpx.Client(base_url="http://gw.test", transport=httpx.MockTransport(fake.handler)),
        )
    )
    return fake


def _rfp(c: TestClient, title: str = "Fictional Jetty TMS", files: list[tuple[str, bytes]] | None = None) -> str:
    return str(create_rfp(c, types=["DES-TMS"], title=title, files=files or [("tender.pdf", TENDER)])["rfp"]["id"])


def _thread(c: TestClient, rid: str) -> str:
    r = c.post(f"/api/v1/rfps/{rid}/chat/threads", json={})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _ask(c: TestClient, tid: str, question: str, **kw: Any) -> dict[str, Any]:
    r = c.post(f"/api/v1/chat/threads/{tid}/messages", json={"question": question, **kw})
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def _sec(c: TestClient, rid: str, name: str, text: str, level: str = "mandatory") -> str:
    r = c.post(f"/api/v1/rfps/{rid}/sections", json={"name": name, "requirementText": text, "requiredLevel": level})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


# ---------------------------------------------------------------------------------------------- answers


def test_cited_answer_from_rfp_requirements_and_library(
    as_admin: TestClient, chat_gw: ChatGateway, seeded: Seeded
) -> None:
    upload(as_admin, [("TMS brochure.pdf", TMS_DOC)], approve=True)
    rid = _rfp(as_admin)
    _sec(as_admin, rid, "Overfill protection", "The overfill protection system shall be certified to SIL 2.")
    tid = _thread(as_admin, rid)
    out = _ask(as_admin, tid, "What SIL level is required for the overfill protection?")
    a = out["answer"]
    assert a["status"] == "ok" and a["model"] == "mock/claude-sonnet-5-5"
    kinds = {c["kind"]: c for c in a["citations"]}
    assert kinds["rfp"]["filename"] == "tender.pdf" and kinds["rfp"]["page"] == 3
    assert kinds["requirement"]["path"] and kinds["library"]["title"] == "TMS brochure"
    assert a["droppedCitations"] == 1 and a["unsupported"] == [len(a["paragraphs"]) - 1]
    assert out["thread"]["title"].startswith("What SIL level") and out["thread"]["messageCount"] == 2

    sent = [r for r in chat_gw.requests if r.get("skill") == "chat"][-1]
    assert sent["tier"] == "standard" and sent["restorePii"] is True
    rfp_doc = next(d["text"] for d in sent["documents"] if d["label"] == "RFP")
    assert "[[P1]]" in rfp_doc and "SIL 2" in rfp_doc

    # Follow-up: history is sent; a short follow-up is retrieved together with the previous question.
    _ask(as_admin, tid, "And the standard?")
    sent2 = [r for r in chat_gw.requests if r.get("skill") == "chat"][-1]
    hist = next(d["text"] for d in sent2["documents"] if d["label"] == "HISTORY")
    assert "What SIL level" in hist and "IEC 61511" in next(
        d["text"] for d in sent2["documents"] if d["label"] == "RFP"
    )
    msgs = as_admin.get(f"/api/v1/chat/threads/{tid}/messages").json()
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]


def test_not_found_without_ai_call_and_model_not_found(as_admin: TestClient, chat_gw: ChatGateway) -> None:
    rid = _rfp(as_admin)
    tid = _thread(as_admin, rid)
    before = len(chat_gw.requests)
    a = _ask(as_admin, tid, "zebra quokka xylophone")["answer"]
    assert a["status"] == "not_found" and "could not find" in a["content"]
    assert not [r for r in chat_gw.requests[before:] if r.get("skill") == "chat"]
    chat_gw.not_found = True
    a = _ask(as_admin, tid, "What is the warranty period?")["answer"]
    assert a["status"] == "not_found" and a["citations"] == []


def test_ai_errors_are_stored_as_failed(as_admin: TestClient, chat_gw: ChatGateway, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from yrfp.core.config import get_settings

    rid = _rfp(as_admin)
    tid = _thread(as_admin, rid)
    monkeypatch.setattr(get_settings(), "ai_enabled", False)
    a = _ask(as_admin, tid, "What is the warranty period?")["answer"]
    assert a["status"] == "failed" and a["error"] == "ai_disabled"
    a = _ask(as_admin, tid, "list the unanswered requirements")["answer"]  # tools still work without AI
    assert a["status"] == "ok" and a["tool"] == "unanswered"


# ---------------------------------------------------------------------------------------------- tools


def test_deterministic_tools(as_admin: TestClient, chat_gw: ChatGateway, db: Session) -> None:
    rid = _rfp(as_admin)
    s1 = _sec(as_admin, rid, "Overfill", "Overfill protection SIL 2.")
    s2 = _sec(as_admin, rid, "Training", "Operator training.", level="good_to_have")
    _sec(as_admin, rid, "Warranty", "Twenty four months warranty.")
    r = as_admin.post(f"/api/v1/sections/{s1}/responses", json={"body": "We comply with SIL 2."})
    assert r.status_code in (200, 201), r.text
    tid = _thread(as_admin, rid)
    before = len(chat_gw.requests)

    un = _ask(as_admin, tid, "List the unanswered requirements")["answer"]
    assert un["tool"] == "unanswered" and {i["name"] for i in un["items"]} == {"Training", "Warranty"}
    assert un["content"] == "2 requirements of 3 have no answer yet."
    mand = _ask(as_admin, tid, "x", tool="mandatory")["answer"]
    assert {(i["name"], i["answered"]) for i in mand["items"]} == {("Overfill", True), ("Warranty", False)}
    gaps = _ask(as_admin, tid, "Show the gaps")["answer"]
    assert gaps["tool"] == "gaps"
    assert {i["name"]: i["reasons"] for i in gaps["items"]} == {"Warranty": ["Mandatory, not answered"]}
    dates = _ask(as_admin, tid, "q", tool="key_dates")["answer"]
    assert dates["tool"] == "key_dates" and "summary" in dates["content"].lower()
    assert not [x for x in chat_gw.requests[before:] if x.get("skill") == "chat"]  # no AI for tools
    assert s2

    assert tools.detect("Which mandatory requirements are still open?") == "mandatory"
    assert tools.detect("Is the SIL requirement mandatory?") is None  # a question about content, not a list
    assert tools.detect("what are the key dates") == "key_dates"


# ---------------------------------------------------------------------------------------------- access, leakage


@pytest.fixture
def people(db: Session, seeded: Seeded) -> dict[str, User]:
    users = {
        "ana": _make_user(db, seeded.tenant_id, "ana@example.com", "Ana Writer", "team_member", [seeded.des_id]),
        "rob": _make_user(db, seeded.tenant_id, "rob@example.com", "Rob Rsbm", "manager", [seeded.rsbm_id]),
        "max": _make_user(db, seeded.tenant_id, "max@example.com", "Max Manager", "manager", [seeded.des_id]),
    }
    db.commit()
    return users


def test_thread_access_and_permissions(
    app, as_admin: TestClient, chat_gw: ChatGateway, people: dict[str, User], db: Session
) -> None:  # type: ignore[no-untyped-def]
    rid = _rfp(as_admin)
    tid = _thread(as_admin, rid)
    _ask(as_admin, tid, "What is the warranty period?")

    ana = user_client(app, "ana@example.com")  # DES team member, not on the RFP team -> cannot see the RFP
    assert ana.get(f"/api/v1/rfps/{rid}/chat/threads").status_code == 404
    assert ana.get(f"/api/v1/chat/threads/{tid}/messages").status_code == 404
    rob = user_client(app, "rob@example.com")  # other domain
    assert rob.post(f"/api/v1/rfps/{rid}/chat/threads", json={}).status_code == 404

    mx = user_client(app, "max@example.com")  # sees the RFP, but not the admin's thread
    assert mx.get(f"/api/v1/rfps/{rid}/chat/threads").json() == []
    assert mx.get(f"/api/v1/chat/threads/{tid}/messages").status_code == 404
    assert mx.post(f"/api/v1/chat/threads/{tid}/messages", json={"question": "hi"}).status_code == 404
    own = _thread(mx, rid)
    assert [t["id"] for t in mx.get(f"/api/v1/rfps/{rid}/chat/threads").json()] == [own]

    # Off by default (privacy): even the admin sees only own threads until the permission is switched on.
    assert {t["id"] for t in as_admin.get(f"/api/v1/rfps/{rid}/chat/threads", params={"everyone": True}).json()} == {
        tid
    }
    assert as_admin.get(f"/api/v1/chat/threads/{own}/messages").status_code == 404
    r = as_admin.put(
        "/api/v1/permissions", json={"role": "admin", "permission": "view_all_chat_threads", "enabled": True}
    )
    assert r.status_code == 200, r.text
    # With view_all_chat_threads: read others' threads, never write into them.
    allt = as_admin.get(f"/api/v1/rfps/{rid}/chat/threads", params={"everyone": True}).json()
    assert {t["id"] for t in allt} == {tid, own} and next(t for t in allt if t["id"] == own)["mine"] is False
    assert as_admin.get(f"/api/v1/chat/threads/{own}/messages").status_code == 200
    assert as_admin.post(f"/api/v1/chat/threads/{own}/messages", json={"question": "hi"}).status_code == 404

    # Rename, delete.
    assert mx.patch(f"/api/v1/chat/threads/{own}", json={"title": "Warranty"}).json()["title"] == "Warranty"
    assert mx.delete(f"/api/v1/chat/threads/{own}").status_code == 204
    assert mx.get(f"/api/v1/chat/threads/{own}/messages").status_code == 404

    # Without use_chat: 403.
    info = mx.get("/api/v1/chat/info").json()
    assert info["canChat"] is True and info["canViewAll"] is False and "gaps" in info["tools"]


def test_no_other_rfp_or_other_domain_content(
    app, as_admin: TestClient, chat_gw: ChatGateway, people: dict[str, User], db: Session
) -> None:  # type: ignore[no-untyped-def]
    # RSBM library content with the same words must never reach a DES RFP's chat; another RFP's pages neither.
    upload(
        as_admin,
        [("rsbm zebra.pdf", text_pdf(["Zebra protocol flare ignition for RSBM."]))],
        domain="RSBM",
        approve=True,
    )
    upload(as_admin, [("des zebra.pdf", text_pdf(["Zebra protocol terminal gateway for DES."]))], approve=True)
    other = _rfp(as_admin, "Other DES tender", files=[("other.pdf", OTHER_TENDER)])
    rid = _rfp(as_admin)
    tid = _thread(as_admin, rid)
    a = _ask(as_admin, tid, "Which zebra protocol is used?")["answer"]
    titles = {c["title"] for c in a["citations"]}
    assert "des zebra" in titles and "rsbm zebra" not in titles and "other.pdf" not in titles
    sent = [r for r in chat_gw.requests if r.get("skill") == "chat"][-1]
    blob = json.dumps(sent["documents"])
    assert "flare" not in blob and "Confidential other tender" not in blob
    # Retrieval functions themselves are scoped to the RFP.
    assert all(s.title == "tender.pdf" for s in retrieval.rfp_pages(db, uuid.UUID(rid), "zebra"))
    assert retrieval.rfp_pages(db, uuid.UUID(other), "zebra")[0].title == "other.pdf"


# ---------------------------------------------------------------------------------------------- retrieval eval


EVAL = [
    ("When is the bid submission deadline?", 1),
    ("Until when can clarification questions be sent?", 1),
    ("How many truck loading bays are in scope?", 2),
    ("Is RFID access control required?", 2),
    ("Which SIL rating does overfill protection need?", 3),
    ("How many operators need training?", 4),
    ("What warranty period is required after acceptance?", 5),
    ("Which spare parts must be quoted?", 6),
    ("Which cybersecurity standard applies?", 7),
    ("In which language are the operation manuals delivered?", 8),
]


def test_retrieval_eval_recall_at_3(as_admin: TestClient, chat_gw: ChatGateway, db: Session) -> None:
    """AI_WORKFLOW §10: chat gate >= 0.85. Retrieval part, deterministic: the page that answers must be in the top 3."""
    rid = uuid.UUID(_rfp(as_admin))
    hits = 0
    for question, page in EVAL:
        pages = [s.page for s in retrieval.rfp_pages(db, rid, question, k=3)]
        hits += page in pages
    assert hits / len(EVAL) >= 0.85, f"recall@3 = {hits}/{len(EVAL)}"


def test_table_of_contents_pages_rank_below_content() -> None:
    """A tender's contents page lists every heading; it must not crowd out the clause itself (found on a real
    tender during Phase 9 testing)."""
    toc = "TABLE OF CONTENTS\n" + "\n".join(f"4.{i} PCS I/O module spare capacity ........ {10 + i}" for i in range(9))
    assert retrieval.is_toc_page(toc)
    assert not retrieval.is_toc_page("4.6.2 I/O Module Spare\nThe PCS I/O modules shall have 30% installed spares.")


def test_excerpt_takes_the_window_where_the_question_words_are() -> None:
    """D-098: on a long page the figure asked for sits far below the first mention of a question word."""
    page = "Gasoline blending unit overview. " + "Filler text about tanks and pumps. " * 60
    page += "The gasoline unit is designed for a maximum of 1,000 m3/h blend flow."
    out = retrieval.excerpt(page, "What is the maximum blend flow of the gasoline unit?", width=300)
    assert "1,000 m3/h" in out and len(out) <= 300
