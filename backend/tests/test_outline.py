"""Phase 12: master proposal TOC (DES-TMS) — catalogue, outline logic, tagging, rendering, workbook, API.

All tender content is fictional. The client's templates ship in the package (D-118) and are only read here.
"""

from __future__ import annotations

import io
import json
import uuid
from types import SimpleNamespace
from typing import Any

import docx
import httpx
import openpyxl
import pytest
from docx.shared import Cm
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import Seeded
from tests.factories import create_rfp
from tests.test_library import FakeGateway, gateway, user_client  # noqa: F401 - fixture
from yrfp.models import AuditEvent, Export, Section
from yrfp.outline import assets, catalog, draft, logic, render, tagging, workbook

CAT = catalog.load("des-tms")


# ---------------------------------------------------------------------------------------------- catalogue


def test_catalog_codes_sections_and_normalising() -> None:
    assert CAT.proposal_type == "DES-TMS"
    assert CAT.section("2.4.2") is not None and CAT.section("App. B") is not None
    assert CAT.section("4.2.1") is not None  # client note: third-party software and licences
    assert CAT.answering_section("D17") == "2.3"
    assert CAT.answering_section("H10.1") == "5.1"
    assert CAT.answering_section("X3") == "9"
    assert CAT.normalise(" d2 ") == "D2"
    assert CAT.normalise("H10.9") == "H10"  # finer sub-topic keeps its parent
    assert CAT.normalise("Z99") == catalog.UNMAPPED  # unknown is held, never forced (rule 7)
    assert CAT.normalise("") == catalog.UNMAPPED
    for name in ("proposal_template.docx", "customer_template.docx", "compliance_template.xlsx"):
        assert len(CAT.asset(name)) > 10_000


# ---------------------------------------------------------------------------------------------- outline logic


def _tags(codes: list[str], informational: tuple[str, ...] = ()) -> list[logic.Tag]:
    return [
        logic.Tag(
            uuid.uuid4(),
            f"5.{i}.",
            f"Clause {i}",
            f"The contractor shall provide item {i}.",
            CAT.normalise(c),
            i,
            node_role="informational" if c in informational else "requirement",
        )
        for i, c in enumerate(codes)
    ]


# Fictional clauses coded like the client's T01 row of the trigger matrix.
T01 = ["B1", "D17", "D2", "D6", "D8", "D9", "D13", "D16", "H7", "H8", "H9", "H11.2", "A3.2", "A6.3", "X3", "A2"]
T01_IN = {"2.3", "2.4.2", "2.4.6", "2.4.8", "2.4.9", "2.4.13", "2.4.16", "3.5", "3.7", "3.8", "4.6", "5.4", "6.2"}
T01_IN |= {"8.2", "8.3", "9", "App. B"}
T01_OUT = {"2.4.4", "2.4.5", "2.4.15", "3.6", "App. C", "App. D"}


def test_outline_reproduces_the_reference_trigger_row() -> None:
    tags = _tags([*T01, "A7"])
    out = logic.build(CAT, tags, logic.Rules(deviations_allowed=False, assumptions_allowed=False))
    by_key = {e.key: e for e in out.entries}
    missing = [k for k in T01_IN if k in by_key and not by_key[k].included]
    assert not missing, missing
    assert all(not by_key[k].included for k in T01_OUT if k in by_key)
    assert not by_key["2.9"].included and "assumption" in by_key["2.9"].reason.lower()
    assert by_key["1.4"].variant == "A"
    # numbering closes up: no gaps among the included 2.4.x sub-sections
    subs = [e.number for e in out.entries if e.included and e.parent == "2.4"]
    assert subs == [f"2.4.{i}" for i in range(1, len(subs) + 1)]
    # every core section is in
    core = [s.number for s in CAT.sections if s.include == "core" and s.number != "2.9"]
    assert all(by_key[k].included for k in core if k in by_key)


def test_unmapped_and_excluded_requirements_are_held_not_forced() -> None:
    tags = _tags(["Z1", "D4", "B1"])
    out = logic.build(
        CAT,
        tags,
        logic.Rules(),
        overrides={"2.4.4": {"include": False, "reason": "Weighbridge is by others"}},
    )
    assert [t.clause for t in out.unmapped] == ["5.0."]
    assert [sec for _, sec in out.unplaced] == ["2.4.4"]
    assert "Excluded by" in out.entry("2.4.4").reason  # type: ignore[union-attr]


def test_rule_detection_from_tender_text() -> None:
    def sec(text: str) -> Any:
        return SimpleNamespace(id=uuid.uuid4(), name="Instructions", requirement_text=text, number="1.2.", path="1.2")

    hints = tagging.detect_rules(
        [
            sec("Bids containing deviations or assumptions will be rejected."),
            sec("The commercial proposal shall be submitted separately from the technical proposal."),
            sec("The technical proposal shall be structured in the following order: A, B, C."),
            sec("The system shall provide gate control."),
        ]
    )
    rules = {(h.rule, h.value) for h in hints}
    assert ("deviationsAllowed", False) in rules
    assert ("separateCommercial", True) in rules
    assert ("buyerStructure", True) in rules
    assert len({h.section_id for h in hints}) == 3


def test_never_generated_values_are_removed_from_drafts() -> None:
    paras, removed = draft.guard(
        [
            "We deliver the system on time. The price is USD 125,000 for the base scope.",
            "Our team has 25 years of experience in terminal automation. Mr Smith leads it.",
            "The architecture is redundant.",
        ]
    )
    assert removed == 3
    assert "USD" not in " ".join(paras) and "Smith" not in " ".join(paras)
    assert draft.BID_TEAM in paras[0] and paras[2] == "The architecture is redundant."


# ---------------------------------------------------------------------------------------------- renderers


def _bundle(rules: dict[str, Any] | None = None, devs: bool = False) -> dict[str, Any]:
    tags = _tags([*T01, "A1.1", "Z9"], informational=())
    out = logic.build(CAT, tags, logic.Rules(deviations_allowed=False, assumptions_allowed=False))
    fid = str(uuid.uuid4())
    num = {i: e.number for e in out.entries for i in e.requirement_ids}
    reqs: list[dict[str, Any]] = [
        {
            "id": "g",
            "clause": "5",
            "path": "5",
            "name": "SCOPE OF WORK",
            "text": "",
            "group": True,
            "role": "informational",
            "depth": 0,
            "ordinal": -1,
            "code": None,
            "response": None,
            "approved": False,
            "compliance": None,
            "remark": None,
            "impact": None,
            "fileId": fid,
            "answeredIn": None,
            "owner": None,
        }
    ]
    for t in tags:
        reqs.append(
            {
                "id": str(t.id),
                "clause": t.clause,
                "path": t.clause,
                "name": t.name,
                "text": t.text,
                "group": False,
                "role": "requirement",
                "depth": 1,
                "ordinal": t.ordinal,
                "code": t.code,
                "response": "We comply with this requirement." if t.ordinal % 2 else None,
                "approved": True,
                "compliance": ("V" if devs and t.ordinal == 3 else "C"),
                "remark": None,
                "impact": None,
                "fileId": fid,
                "answeredIn": num.get(t.id),
                "owner": "Solution engineer",
            }
        )
    return {
        "catalog": {"id": "des-tms", "version": CAT.version},
        "rfp": {"title": "Fictional Harbour TMS", "customer": "Fictional Harbour Terminals", "reference": "RFQ-0042"},
        "rules": {
            "deviations_allowed": False,
            "assumptions_allowed": False,
            "separate_commercial": False,
            "buyer_structure": False,
            "confirmed": True,
            **(rules or {}),
        },
        "entries": [
            {
                "key": e.key,
                "number": e.number,
                "title": e.title,
                "level": e.level,
                "kind": e.kind,
                "included": e.included,
                "reason": e.reason,
                "owners": e.owners,
                "ownerName": None,
                "codes": e.codes,
                "variant": e.variant,
                "volume": e.volume,
                "requirementIds": [str(i) for i in e.requirement_ids],
                "contextIds": [],
                "triggerClauses": e.trigger_clauses,
            }
            for e in out.entries
        ],
        "requirements": reqs,
        "files": {fid: {"filename": "Scope of Work.pdf", "title": "Scope of Work"}},
        "unmapped": [{"id": str(t.id), "clause": t.clause, "name": t.name, "code": t.code} for t in out.unmapped],
        "unplaced": [],
        "outOfScope": [],
        "crossRefs": [],
        "architecture": {},
        "drafts": {},
    }


def _render(variant: str, b: dict[str, Any], **kw: Any) -> bytes:
    tpl = "proposal_template.docx" if variant == "internal" else "customer_template.docx"
    return render.render(
        render.RenderInput(template=CAT.asset(tpl), variant=variant, bundle=b, subjects=dict(CAT.codes), **kw)
    ).data


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (120, 60), "white").save(buf, "PNG")
    return buf.getvalue()


def _headings(data: bytes) -> list[str]:
    d = docx.Document(io.BytesIO(data))
    return [p.text for p in d.paragraphs if p.style is not None and (p.style.name or "").startswith("Heading")]


def test_customer_export_has_no_internal_content_and_follows_the_outline() -> None:
    b = _bundle()
    data = _render("customer", b, drafts={"1.1": ["A drafted introduction."]}, architecture_image=_png())
    assert render.internal_leaks(data) == []
    heads = _headings(data)
    assert not any("delete before issue" in h.lower() for h in heads)
    assert not any("Proposal Basis and Assumptions" in h for h in heads)  # 2.9 removed by the tender rule
    assert "2.9  Customer Scope of Work and Inputs" in heads  # numbering closes up
    assert not any("Weighbridge" in h for h in heads)  # 2.4.4 not triggered
    text = "\n".join(p.text for p in docx.Document(io.BytesIO(data)).paragraphs)
    assert "A drafted introduction." in text
    assert "Fictional Harbour Terminals" in text and "[Customer]" not in text
    assert "No deviations" in text


def test_internal_draft_keeps_guidance_with_reason_and_held_items() -> None:
    data = _render("internal", _bundle())
    text = "\n".join(p.text for p in docx.Document(io.BytesIO(data)).paragraphs)
    assert "How to use this template" in text
    assert "Platform  Core: always included." in text
    assert "Internal annex: requirements held for review" in text
    assert render.internal_leaks(data)  # the internal draft is the one that carries them


def test_clause_rows_keep_the_tender_numbers() -> None:
    data = _render("customer", _bundle())
    d = docx.Document(io.BytesIO(data))
    clauses = {r.cells[0].text for t in d.tables for r in t.rows[1:]}
    assert {"5.1.", "5.2.", "5.8."} <= clauses


def test_workbook_one_code_per_row_and_customer_drops_internal_columns() -> None:
    b = _bundle(devs=True)
    tpl = CAT.asset("compliance_template.xlsx")
    internal = workbook.build(b, tpl, variant="internal", head={"reference": "RFQ-0042", "project": "Fictional"})
    stats = workbook.check(internal)
    assert stats == {"sheets": 1, "rowsWithoutOneCode": 0, "deviations": 1, "deviationsForbidden": True}
    wb = openpyxl.load_workbook(io.BytesIO(internal))
    ws = wb[next(n for n in wb.sheetnames if n.startswith("Compliance"))]
    assert ws["A8"].value == "5.0." and ws["M8"].value  # master ID column
    assert "REMOVE V/A" in str(wb["Summary"]["J5"].value)
    assert wb["Deviation List"]["C6"].value == "5.3."
    customer = workbook.build(b, tpl, variant="customer", head={})
    wc = openpyxl.load_workbook(io.BytesIO(customer))
    assert "Read me" not in wc.sheetnames
    cs = wc[next(n for n in wc.sheetnames if n.startswith("Compliance"))]
    assert cs["M6"].value is None and cs["L6"].value == "Check"


# ---------------------------------------------------------------------------------------------- figures


def _proposal_with_architecture() -> bytes:
    d = docx.Document()
    d.add_heading("2.1 System Architecture", level=2)
    img = Image.new("RGB", (200, 100), "white")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    d.add_picture(io.BytesIO(buf.getvalue()), width=Cm(8))
    d.add_paragraph("Figure 1: Overall system architecture")
    d.add_heading("3 Project Execution", level=1)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def test_figures_are_found_with_heading_and_caption() -> None:
    figs = assets.figures(_proposal_with_architecture())
    assert len(figs) == 1
    assert figs[0]["heading"] == "2.1 System Architecture"
    assert figs[0]["caption"] == "Figure 1: Overall system architecture"
    assert figs[0]["contentType"] == "image/png"
    flagged = assets.flag_names(
        "TMS SERVER  ACME Terminal  QRTX  DCS", current_customer="Fictional Harbour", known_customers=["ACME Terminal"]
    )
    assert "ACME Terminal" in flagged and "QRTX" in flagged and "DCS" not in flagged


# ---------------------------------------------------------------------------------------------- API


class OutlineGateway(FakeGateway):
    """Adds the Phase 12 skills: master-code tagging and section drafting."""

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        skill = body.get("skill")
        if request.url.path != "/v1/complete" or skill not in ("tag-master-codes", "draft-outline-section"):
            return super().handler(request)
        self.requests.append({**body, "path": request.url.path})
        if skill == "draft-outline-section" and getattr(self, "truncate_below", 0) > int(body.get("maxTokens", 0)):
            return httpx.Response(
                502, json={"code": "output_truncated", "detail": "The AI response was cut off before it finished."}
            )
        if skill == "tag-master-codes":
            refs = [line.split("]")[0][1:] for line in body["instruction"].splitlines() if line.startswith("[r")]
            data: dict[str, Any] = {
                "items": [{"ref": r, "masterCode": "D2" if i == 0 else "NOT-A-CODE"} for i, r in enumerate(refs)]
            }
        else:
            data = {"paragraphs": ["Drafted section text.", "The price is USD 10,000."]}
        return httpx.Response(
            200,
            json={
                "requestId": "x",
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
def outline_gw(gateway: FakeGateway) -> OutlineGateway:  # noqa: F811
    from yrfp.ai import client as ai_client
    from yrfp.core.config import get_settings

    fake = OutlineGateway()
    ai_client.set_ai_client(
        ai_client.GatewayClient(
            get_settings(), http=httpx.Client(base_url="http://gw.test", transport=httpx.MockTransport(fake.handler))
        )
    )
    return fake


def _rfp(c: TestClient, types: list[str] | None = None) -> str:
    r = create_rfp(c, types=types or ["DES-TMS"], customer="Fictional Harbour Terminals", referenceNumber="RFQ-0042")
    return str(r["rfp"]["id"])


def _section(c: TestClient, rid: str, name: str, text: str) -> str:
    r = c.post(f"/api/v1/rfps/{rid}/sections", json={"name": name, "requirementText": text})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _code(c: TestClient, sid: str, code: str, expect: int = 200) -> dict[str, Any]:
    r = c.put(f"/api/v1/sections/{sid}/master-code", json={"code": code})
    assert r.status_code == expect, r.text
    return r.json()  # type: ignore[no-any-return]


def test_rfp_without_master_toc_has_no_outline(as_admin: TestClient) -> None:
    rid = str(create_rfp(as_admin, domain="DES")["rfp"]["id"])
    r = as_admin.get(f"/api/v1/rfps/{rid}/outline")
    assert r.status_code in (200, 409)
    if r.status_code == 409:
        assert r.json()["code"] == "no_master_catalog"


def test_outline_api_codes_overrides_and_permissions(
    app,
    as_admin: TestClient,
    seeded: Seeded,
    db: Session,  # type: ignore[no-untyped-def]
) -> None:
    rid = _rfp(as_admin)
    gate = _section(as_admin, rid, "Gate control", "The system shall verify drivers at the terminal gates.")
    weigh = _section(as_admin, rid, "Weighbridge", "The system shall read the weighbridges.")
    odd = _section(as_admin, rid, "Odd", "The contractor shall paint the fence.")
    _code(as_admin, gate, "D2")
    _code(as_admin, weigh, "d4")
    _code(as_admin, odd, "U1")
    bad = as_admin.put(f"/api/v1/sections/{odd}/master-code", json={"code": "ZZ9"})
    assert bad.status_code in (400, 422)

    o = as_admin.get(f"/api/v1/rfps/{rid}/outline").json()
    by_key = {e["key"]: e for e in o["entries"]}
    assert by_key["2.4.2"]["included"] and by_key["2.4.4"]["included"]
    assert [x["name"] for x in o["unmapped"]] == ["Odd"]
    assert o["tagging"]["reviewed"] == 3

    # excluding needs a reason and the current version
    r = as_admin.patch(
        f"/api/v1/rfps/{rid}/outline", json={"version": o["version"], "sections": [{"key": "2.4.4", "include": False}]}
    )
    assert r.status_code in (400, 422), r.text
    r = as_admin.patch(
        f"/api/v1/rfps/{rid}/outline",
        json={
            "version": o["version"],
            "sections": [{"key": "2.4.4", "include": False, "reason": "Weighbridge by others"}],
        },
    )
    assert r.status_code == 200, r.text
    o2 = r.json()
    assert [x["name"] for x in o2["unplaced"]] == ["Weighbridge"]
    stale = as_admin.patch(f"/api/v1/rfps/{rid}/outline", json={"version": o["version"], "rules": {"confirmed": True}})
    assert stale.status_code == 409
    actions = set(db.execute(select(AuditEvent.action)).scalars())
    assert {"outline.update", "requirement.master_code"} <= actions

    member = user_client(app, seeded.member.email)
    assert member.patch(f"/api/v1/rfps/{rid}/outline", json={"version": o2["version"]}).status_code in (403, 404)


def test_tagging_holds_unknown_codes_as_unmapped(as_admin: TestClient, outline_gw: OutlineGateway, db: Session) -> None:
    rid = _rfp(as_admin)
    a = _section(as_admin, rid, "Loading bays", "The system shall control the loading bays.")
    b = _section(as_admin, rid, "Something", "The contractor shall do something unusual.")
    r = as_admin.post(f"/api/v1/rfps/{rid}/outline/tagging?onlyUntagged=true")
    assert r.status_code == 202, r.text
    db.expire_all()
    codes = {str(s.id): (s.master_code, s.master_code_source) for s in db.execute(select(Section)).scalars()}
    assert codes[a] == ("D2", "ai") and codes[b] == ("U1", "ai")
    req = next(x for x in outline_gw.requests if x.get("skill") == "tag-master-codes")
    assert req["tier"] == "heavy"
    # a human-reviewed code is not overwritten by a re-run
    _code(as_admin, b, "H8")
    as_admin.post(f"/api/v1/rfps/{rid}/outline/tagging?onlyUntagged=false")
    db.expire_all()
    assert db.get(Section, uuid.UUID(b)).master_code == "H8"  # type: ignore[union-attr]


def test_internal_and_customer_exports(as_admin: TestClient, outline_gw: OutlineGateway, db: Session) -> None:
    rid = _rfp(as_admin)
    s1 = _section(as_admin, rid, "Loading bays", "The system shall control the loading bays.")
    s2 = _section(as_admin, rid, "Quality", "The contractor shall run FAT and SAT.")
    _code(as_admin, s1, "D2")
    _code(as_admin, s2, "H7")

    r = as_admin.post(f"/api/v1/rfps/{rid}/outline/exports", json={"variant": "internal", "generate": True})
    assert r.status_code == 202, r.text
    exp = r.json()
    db.expire_all()
    row = db.get(Export, uuid.UUID(exp["id"]))
    assert row is not None and row.status == "ready", row.error if row else None
    assert row.stats["mode"] == "master_toc" and row.stats["drafting"]["calls"] >= 1
    assert row.stats["drafting"]["guarded"] >= 1  # the price sentence was removed
    d = as_admin.get(f"/api/v1/exports/{exp['id']}/download?format=docx")
    assert d.status_code == 200 and "internal%20draft" in d.headers["content-disposition"]
    x = as_admin.get(f"/api/v1/exports/{exp['id']}/download?format=xlsx")
    assert x.status_code == 200
    assert workbook.check(x.content)["rowsWithoutOneCode"] == 2  # no compliance codes yet: the Check column flags them
    text = "\n".join(p.text for p in docx.Document(io.BytesIO(d.content)).paragraphs)
    assert "Drafted section text." in text and "USD 10,000" not in text

    # the customer export is blocked until rules, codes and the architecture are settled
    blocked = as_admin.post(f"/api/v1/rfps/{rid}/outline/exports", json={"variant": "customer"})
    assert blocked.status_code == 409 and blocked.json()["code"] == "export_blocked"

    up = as_admin.post(
        f"/api/v1/rfps/{rid}/outline/architecture/upload", files=[("file", ("arch.png", _png(), "image/png"))]
    )
    assert up.status_code == 200, up.text
    assert up.json()["architecture"]["reviewed"] is True
    bad = as_admin.post(
        f"/api/v1/rfps/{rid}/outline/architecture/upload", files=[("file", ("x.png", b"not an image", "image/png"))]
    )
    assert bad.status_code == 400

    r = as_admin.post(
        f"/api/v1/rfps/{rid}/outline/exports",
        json={"variant": "customer", "generate": False, "overrideReason": "Pilot check with codes still open"},
    )
    assert r.status_code == 202, r.text
    db.expire_all()
    row = db.get(Export, uuid.UUID(r.json()["id"]))
    assert row is not None and row.status == "ready", row.error if row else None
    d = as_admin.get(f"/api/v1/exports/{row.id}/download?format=docx")
    assert render.internal_leaks(d.content) == []
    wb = openpyxl.load_workbook(io.BytesIO(as_admin.get(f"/api/v1/exports/{row.id}/download?format=xlsx").content))
    assert "Read me" not in wb.sheetnames


def test_cut_off_section_drafts_are_retried_with_more_room(
    as_admin: TestClient, outline_gw: OutlineGateway, db: Session
) -> None:
    from yrfp.outline import draft

    outline_gw.truncate_below = draft.RETRY_MAX_TOKENS  # type: ignore[attr-defined]  # the first try is cut off
    rid = _rfp(as_admin)
    _code(as_admin, _section(as_admin, rid, "Loading bays", "The system shall control the loading bays."), "D2")
    exp = as_admin.post(f"/api/v1/rfps/{rid}/outline/exports", json={"variant": "internal", "generate": True}).json()
    db.expire_all()
    row = db.get(Export, uuid.UUID(exp["id"]))
    assert row is not None and row.status == "ready"
    assert row.stats["drafting"]["calls"] >= 1 and row.stats["drafting"]["failed"] == 0
    sizes = [r["maxTokens"] for r in outline_gw.requests if r["skill"] == "draft-outline-section"]
    assert draft.MAX_TOKENS in sizes and draft.RETRY_MAX_TOKENS in sizes


def test_code_legend_carries_the_client_trigger_rules() -> None:
    prompt = catalog.codes_prompt(CAT)
    d8 = next(line for line in prompt.splitlines() if line.startswith("D8:"))
    assert "switches on 2.4.8" in d8 and "custody metering" in d8.lower()
    assert "A4.3 is only for clarifications" in prompt
    assert "same clause wording always gets the same code" in prompt
