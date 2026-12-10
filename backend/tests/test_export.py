"""Phase 9: export templates and export — template analysis, golden-file fidelity on the three fictional sample
masters (TMS, Blending, RSBM), manifest editing / versions / activation / default / archive, readiness validation
with audited override, rendering with AI synthesis, Excel questionnaire fill-in-place, domain isolation, publish,
regenerate and delete. Fictional data only."""

from __future__ import annotations

import io
import json
import re
import zipfile
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from lxml import etree
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import Seeded
from tests.factories import create_rfp
from tests.test_library import FakeGateway, gateway, user_client  # noqa: F401 - fixture
from yrfp.export import docx_tools as dt
from yrfp.export import samples
from yrfp.export.analysis import analyse
from yrfp.export.render import ManifestSection, RenderInput, RequirementItem, render
from yrfp.models import AuditEvent, Export, LibraryItem, RfpFile, Section

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
VALUES = {
    "<<Customer>>": "Fictional Harbour Terminals",
    "<<Tender Title>>": "Jetty TMS Upgrade",
    "<<RFQ No>>": "RFQ-0042",
    "<<Yokogawa Ref>>": "TLS-26-12-001",
    "<<Revision>>": "A",
    "<<Date>>": "2 December 2026",
    "<<Prepared By>>": "Ada Admin",
}
REQS = [
    RequirementItem("1", "1", "General", 0, True),
    RequirementItem(
        "1.1",
        "1.1",
        "Redundancy",
        1,
        False,
        "Controllers shall be redundant.",
        "Yes.\n- Dual CPU\n- Hot standby",
        "C — Complies",
    ),
    RequirementItem("1.2", "1.2", "Training", 1, False, "Train twelve operators.", None),
]


# ---------------------------------------------------------------------------------------------- analysis (pure)


def test_analysis_of_the_three_sample_masters() -> None:
    tms = analyse(samples.des_tms())
    assert [s.heading_text for s in tms.sections] == [
        "Executive Summary",
        "Proposed Solution",
        "Scope of Supply",
        "Project Execution Plan",
        "Commercial",
        "Response to Customer Requirements",
        "Standard Module Descriptions",
    ]
    modes = {s.heading_text: s.fill_mode for s in tms.sections}
    assert modes["Executive Summary"] == "synthesise" and modes["Project Execution Plan"] == "keep"
    assert modes["Response to Customer Requirements"] == "responses"
    commercial = next(s for s in tms.sections if s.heading_text == "Commercial")
    assert commercial.is_optional and commercial.fill_mode == "keep"  # prices are never generated (Q-25)
    assert tms.styles["headings"]["1"] == "YKGHeading1"  # custom style based on Heading 1
    bindings = {p.token: p.binding for p in tms.placeholders}
    assert bindings == {
        "<<Customer>>": "rfp.customer",
        "<<Date>>": "today",
        "<<Prepared By>>": "actor.name",
        "<<RFQ No>>": "rfp.reference_number",
        "<<Revision>>": "ask",
        "<<Tender Title>>": "rfp.title",
        "<<Yokogawa Ref>>": "ask",
    }
    assert {p.token: p.occurrences for p in tms.placeholders}["<<Revision>>"] == 3  # body, table and header
    assert len(tms.boilerplate) == 4 and any("review comments" in w for w in tms.warnings)

    rsbm = analyse(samples.rsbm_a11())  # chapter style that only has an outline level
    assert rsbm.sections[0].heading_text == "1 General"
    assert rsbm.sections[-1].fill_mode == "responses"
    blending = analyse(samples.des_blending())
    assert not any(s.fill_mode == "responses" for s in blending.sections)  # chapter will be appended


def test_analysis_rejects_non_docx() -> None:
    from yrfp.export.analysis import TemplateUnsupported

    with pytest.raises(TemplateUnsupported):
        analyse(b"PK\x03\x04 not really a package")


# ---------------------------------------------------------------------------------------------- fidelity (golden)


def _parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return {n: zf.read(n) for n in zf.namelist()}


def _c14n(xml: bytes) -> bytes:
    return etree.tostring(etree.fromstring(xml), method="c14n")


def _render(template: bytes, **kw: Any) -> tuple[bytes, dict[str, Any]]:
    a = analyse(template)
    excluded = kw.pop("excluded", set())
    inp = RenderInput(
        template=template,
        sections=[
            ManifestSection(s.ordinal, s.heading_text, s.fill_mode, s.heading_text in excluded) for s in a.sections
        ],
        placeholders=dict(VALUES),
        boilerplate=[b["text"] for b in a.boilerplate],
        styles=a.styles,
        requirements=REQS,
        **kw,
    )
    r = render(inp)
    return r.data, r.stats


GOLDEN_HEADINGS = {
    "des_tms": [
        (1, "Executive Summary"),
        (1, "Proposed Solution"),
        (2, "System Architecture"),
        (1, "Scope of Supply"),
        (2, "Hardware"),
        (2, "Software"),
        (1, "Project Execution Plan"),
        (1, "Response to Customer Requirements"),
        (2, "1 General"),
        (3, "1.1 Redundancy"),
        (3, "1.2 Training"),
        (1, "Standard Module Descriptions"),
        (2, "Master Data Module"),
        (2, "Order Management Module"),
        (2, "Terminal Operation Module"),
        (2, "Inventory Module"),
    ],
    "des_blending": [
        (1, "Introduction"),
        (1, "Blending Solution"),
        (1, "Scope of Supply"),
        (1, "Training"),
        (1, "Warranty and Support"),
        (1, "Exclusions"),
        (1, "Response to Customer Requirements"),
        (2, "1 General"),
        (3, "1.1 Redundancy"),
        (3, "1.2 Training"),
    ],
    "rsbm_a11": [
        (1, "1 General"),
        (1, "2 Basis of Proposal"),
        (1, "3 Assumptions"),
        (1, "4 Exclusions"),
        (1, "5 Table of Compliance"),
        (2, "1 General"),
        (3, "1.1 Redundancy"),
        (3, "1.2 Training"),
    ],
}


@pytest.mark.parametrize("name", ["des_tms", "des_blending", "rsbm_a11"])
def test_render_keeps_template_fidelity(name: str) -> None:
    template = getattr(samples, name)()
    excluded = {"Commercial"} if name == "des_tms" else set()
    out, stats = _render(template, excluded=excluded, synthesised={1: ["Synthesised opening paragraph."]})
    before, after = _parts(template), _parts(out)

    # 1. Package parts other than the document, headers / footers, settings, comments and core properties are
    #    unchanged: styles, numbering, theme, fonts, images.
    changed = {"word/document.xml", "word/settings.xml", "docProps/core.xml", "word/comments.xml"}
    for part, data in before.items():
        if part in changed or re.match(r"word/(header|footer)\d*\.xml$", part):
            continue
        assert part in after, part
        if part.endswith(".xml") or part.endswith(".rels"):
            assert _c14n(after[part]) == _c14n(data), f"{part} changed"
        else:
            assert after[part] == data, f"{part} changed"
    assert set(after) == set(before)

    # 2. Headers and footers: only the placeholder text changed; the PAGE field survives.
    for part in before:
        if re.match(r"word/(header|footer)\d*\.xml$", part):
            text_before = before[part].decode()
            for token, value in VALUES.items():
                text_before = text_before.replace(token.replace("<", "&lt;").replace(">", "&gt;"), value)
            assert _c14n(after[part]) == _c14n(text_before.encode()), f"{part} changed beyond placeholders"
    footers = b"".join(v for k, v in after.items() if "footer" in k)
    assert b"PAGE" in footers

    doc = dt.load(out)
    # 3. Same number of section breaks and images; no placeholder left; instructions and comments gone.
    breaks = len(dt.load(template).element.body.findall(f".//{W}sectPr"))
    assert len(doc.element.body.findall(f".//{W}sectPr")) == breaks == 2
    assert len(doc.inline_shapes) == len(dt.load(template).inline_shapes) == 1
    full = "\n".join(dt.para_text(p) for _, root in dt.all_story_roots(doc) for p in dt.paragraphs(root))
    assert "<<" not in full and "Jetty TMS Upgrade" in full and "TLS-26-12-001" in full
    assert "[Insert" not in full and "Guidance:" not in full
    assert not list(doc.element.body.iter(f"{W}commentReference"))
    comments = after.get("word/comments.xml", b"")
    assert b"Keep this under one page" not in comments and b"<w:comment " not in comments
    assert doc.settings.element.find(f"{W}updateFields") is not None
    assert stats["unresolvedPlaceholders"] == [] and stats["requirements"] == 2

    # 4. Golden outline: chapters in order, response chapter in the right place, excluded chapter gone.
    styles = dt.style_info(doc)
    assert [(h.level, h.text) for h in dt.headings(doc, styles)] == GOLDEN_HEADINGS[name]
    assert "[No response provided]" in full and "Requirement: Controllers shall be redundant." in full
    assert "Synthesised opening paragraph." in full
    if name == "des_tms":
        assert "Prices are provided in a separate commercial proposal." not in full


def test_split_placeholder_keeps_first_run_formatting() -> None:
    out, _ = _render(samples.des_tms())
    doc = dt.load(out)
    p = next(p for p in doc.paragraphs if p.text.startswith("Prepared for"))
    assert p.text == "Prepared for Fictional Harbour Terminals"
    bold = [r for r in p.runs if r.bold]
    assert bold and bold[0].text == "Fictional Harbour Terminals"


def test_xml_invalid_characters_from_pdf_text_are_dropped() -> None:
    # PDF extraction leaves U+FFFE (soft hyphen) and control characters in library text; AI chapters copy them.
    out, _ = _render(samples.des_tms(), synthesised={1: ["Sub￾total $ 20,000\x0b Grand\x00 Total"]})
    full = "\n".join(p.text for p in dt.load(out).paragraphs)
    assert "Subtotal $ 20,000 Grand Total" in full
    assert dt.xml_safe("a￾b\x07c\U0001f600\td") == "abc\U0001f600\td"


def test_response_chapter_can_be_left_out() -> None:
    out, stats = _render(samples.des_tms(), include_responses=False)
    full = "\n".join(p.text for p in dt.load(out).paragraphs)
    assert stats["responseChapter"] == "not included" and stats["requirements"] == 0
    assert "Dual CPU" not in full and "Train twelve operators." not in full and "[No response provided]" not in full


def test_markdown_table_in_chapter_text_becomes_a_word_table() -> None:
    table = "\n".join(
        [
            "| Item | Description | Qty |",
            "|---|---|---|",
            "| Operator workstation | Industrial PC | 2 |",
            "| Server | Rack | 1 |",
        ]
    )
    template = samples.des_tms()
    before = len(dt.load(template).tables)
    out, _ = _render(template, synthesised={1: ["Hardware supplied:", table, "| lone | row |"]})
    doc = dt.load(out)
    assert len(doc.tables) == before + 1
    t = next(t for t in doc.tables if t.rows[0].cells[0].text == "Item")
    assert [[c.text for c in r.cells] for r in t.rows] == [
        ["Item", "Description", "Qty"],
        ["Operator workstation", "Industrial PC", "2"],
        ["Server", "Rack", "1"],
    ]
    full = "\n".join(p.text for p in doc.paragraphs)
    assert "Hardware supplied:" in full and "lone | row" in full and "|---|" not in full


def test_chapter_text_cleanup_keeps_tables_and_bullets() -> None:
    from yrfp.export.ai import _clean_paragraph

    assert _clean_paragraph("  Two   lines\nof prose ") == "Two lines of prose"
    assert _clean_paragraph("| A | B |\n |---|---| \n| 1 | 2 |\n") == "| A | B |\n|---|---|\n| 1 | 2 |"
    assert _clean_paragraph("- one\n- two") == "- one\n- two"


def test_compliance_column_and_matrix_use_template_table_style() -> None:
    out, _ = _render(samples.des_tms(), include_compliance=True)
    doc = dt.load(out)
    full = "\n".join(p.text for p in doc.paragraphs)
    assert "Compliance: C — Complies" in full
    table = doc.tables[-1]
    assert [c.text for c in table.rows[0].cells] == ["Ref.", "Requirement", "Compliance", "Remark"]
    assert table.style is not None and table.style.name == "Table Grid"


# ---------------------------------------------------------------------------------------------- API helpers


class ExportGateway(FakeGateway):
    """Adds the two Phase 9 skills: chapter guidance and chapter synthesis."""

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        skill = body.get("skill")
        if request.url.path != "/v1/complete" or skill not in ("template-analysis", "export-synthesise"):
            return super().handler(request)
        self.requests.append({**body, "path": request.url.path})
        docs = {d["label"]: d["text"] for d in body.get("documents", [])}
        if skill == "template-analysis":
            ords = [int(m) for m in re.findall(r"^(\d+)\. ", docs.get("TEMPLATE", ""), re.M)]
            data: dict[str, Any] = {"sections": [{"ordinal": o, "guidance": f"AI guidance {o}"} for o in ords]}
        else:
            n = len(re.findall(r"\[\[A\d+\]\]", docs.get("ANSWERS", "")))
            data = {"paragraphs": [f"Synthesised from {n} approved answer(s).", "- first point"]}
        return httpx.Response(
            200,
            json={
                "requestId": "x",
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
def export_gw(gateway: FakeGateway) -> ExportGateway:  # noqa: F811
    from yrfp.ai import client as ai_client
    from yrfp.core.config import get_settings

    fake = ExportGateway()
    ai_client.set_ai_client(
        ai_client.GatewayClient(
            get_settings(), http=httpx.Client(base_url="http://gw.test", transport=httpx.MockTransport(fake.handler))
        )
    )
    return fake


def _upload(
    c: TestClient, data: bytes, expect: int = 201, filename: str = "master.docx", **meta: Any
) -> dict[str, Any]:
    m = {"name": "TMS master", "businessDomain": "DES", "proposalTypeCodes": ["DES-TMS"], **meta}
    r = c.post(
        "/api/v1/export-templates",
        data={"data": json.dumps(m)},
        files=[("file", (filename, data, "application/octet-stream"))],
    )
    assert r.status_code == expect, r.text
    return r.json()  # type: ignore[no-any-return]


def _accept(c: TestClient, tid: str, **changes: Any) -> dict[str, Any]:
    man = c.get(f"/api/v1/export-templates/{tid}/manifest").json()
    body = {"version": man["template"]["version"], "accept": True, **changes}
    r = c.put(f"/api/v1/export-templates/{tid}/manifest", json=body)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def _ready_template(c: TestClient, data: bytes | None = None, **meta: Any) -> str:
    t = _upload(c, data or samples.des_tms(), **meta)
    man = c.get(f"/api/v1/export-templates/{t['id']}/manifest").json()
    asks = [
        {"id": p["id"], "binding": "constant", "constantValue": "TLS-26-12-001" if "Ref" in p["token"] else "A"}
        for p in man["placeholders"]
        if p["binding"] == "ask"
    ]
    _accept(c, t["id"], placeholders=asks)
    return str(t["id"])


def _section(c: TestClient, rid: str, name: str, text: str, **kw: Any) -> str:
    r = c.post(f"/api/v1/rfps/{rid}/sections", json={"name": name, "requirementText": text, **kw})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _answer_and_approve(c: TestClient, sid: str, body: str, approve: bool = True) -> None:
    assert c.post(f"/api/v1/sections/{sid}/responses", json={"body": body}).status_code == 201
    if approve:
        assert c.post(f"/api/v1/sections/{sid}/submit").status_code == 200
        r = c.post(f"/api/v1/sections/{sid}/approve", json={})
        assert r.status_code == 200, r.text


def _rfp(c: TestClient, **fields: Any) -> str:
    return str(
        create_rfp(c, types=["DES-TMS"], customer="Fictional Harbour Terminals", referenceNumber="RFQ-0042", **fields)[
            "rfp"
        ]["id"]
    )


def _readiness(c: TestClient, rid: str, **body: Any) -> dict[str, Any]:
    r = c.post(f"/api/v1/rfps/{rid}/export/readiness", json=body)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


# ---------------------------------------------------------------------------------------------- templates API


def test_template_upload_manifest_versions_default_archive(
    app, as_admin: TestClient, export_gw: ExportGateway, seeded: Seeded
) -> None:  # type: ignore[no-untyped-def]
    master = samples.des_tms()  # generated files differ by timestamp: keep the same bytes
    t = _upload(as_admin, master)
    assert t["status"] == "needs_review" and t["sections"] == 7 and t["placeholders"] == 7 and not t["isActive"]
    man = as_admin.get(f"/api/v1/export-templates/{t['id']}/manifest").json()
    assert man["sections"][0]["guidanceSource"] == "title" and not export_gw.requests  # no AI on upload
    r = as_admin.post(f"/api/v1/export-templates/{t['id']}/suggest-guidance")
    assert r.status_code == 202, r.text
    man = as_admin.get(f"/api/v1/export-templates/{t['id']}/manifest").json()
    # AI guidance ran on demand for unedited chapters (light tier).
    assert man["sections"][0]["guidance"] == "AI guidance 1" and man["sections"][0]["guidanceSource"] == "ai"
    assert any(r["skill"] == "template-analysis" and r["tier"] == "light" for r in export_gw.requests)

    sec = man["sections"][1]
    ph = next(p for p in man["placeholders"] if p["token"] == "<<Yokogawa Ref>>")
    edited = _accept(
        as_admin,
        t["id"],
        sections=[{"id": sec["id"], "fillMode": "keep", "guidance": "Keep the standard solution text."}],
        placeholders=[{"id": ph["id"], "binding": "constant", "constantValue": "TLS-26-12-001"}],
        settings={
            "chapterTitle": "Technical Clarifications",
            "includeRequirementText": False,
            "includeCompliance": True,
            "updateToc": True,
        },
    )
    assert edited["template"]["status"] == "ready" and edited["template"]["isActive"]
    assert edited["sections"][1]["fillMode"] == "keep" and edited["sections"][1]["guidanceSource"] == "human"
    assert edited["settings"]["chapterTitle"] == "Technical Clarifications"

    # Two response chapters are refused; a stale version is refused.
    resp = next(s for s in edited["sections"] if s["fillMode"] == "responses")
    other = edited["sections"][0]
    r = as_admin.put(
        f"/api/v1/export-templates/{t['id']}/manifest",
        json={"version": edited["template"]["version"], "sections": [{"id": other["id"], "fillMode": "responses"}]},
    )
    assert r.status_code == 400 and r.json()["code"] == "several_response_chapters"
    assert resp["fillMode"] == "responses"
    r = as_admin.put(f"/api/v1/export-templates/{t['id']}/manifest", json={"version": 1})
    assert r.status_code == 412

    # New version: edits are kept, it needs acceptance and activation; v1 stays active meanwhile.
    v2 = as_admin.post(
        f"/api/v1/export-templates/{t['id']}/versions",
        files=[("file", ("master v2.docx", master, "application/octet-stream"))],
    )
    assert v2.status_code == 400 and "identical" in v2.json()["detail"]  # same bytes
    other_bytes = samples.des_blending()
    v2 = as_admin.post(
        f"/api/v1/export-templates/{t['id']}/versions",
        files=[("file", ("master v2.docx", other_bytes, "application/octet-stream"))],
    )
    assert v2.status_code == 201, v2.text
    v2j = v2.json()
    assert v2j["versionNo"] == 2 and v2j["familyId"] == t["id"] and not v2j["isActive"]
    assert as_admin.post(f"/api/v1/export-templates/{v2j['id']}/activate").status_code == 409  # not accepted yet
    man2 = as_admin.get(f"/api/v1/export-templates/{v2j['id']}/manifest").json()
    ph2 = next(p for p in man2["placeholders"] if p["token"] == "<<Yokogawa Ref>>")
    assert ph2["binding"] == "constant" and ph2["constantValue"] == "TLS-26-12-001"  # edit carried over
    _accept(as_admin, v2j["id"])
    assert as_admin.post(f"/api/v1/export-templates/{v2j['id']}/activate").status_code == 200
    versions = as_admin.get(f"/api/v1/export-templates/{t['id']}/versions").json()
    assert [(v["versionNo"], v["isActive"]) for v in versions] == [(2, True), (1, False)]
    listed = as_admin.get("/api/v1/export-templates").json()
    assert [x["versionNo"] for x in listed if x["familyId"] == t["id"]] == [2]

    # Default per domain moves; archive hides and clears default.
    d = as_admin.post(f"/api/v1/export-templates/{v2j['id']}/default", json={"value": True}).json()
    assert d["isDefault"]
    t2 = _ready_template(as_admin, samples.des_blending(), name="Blending master", proposalTypeCodes=["DES-BLENDING"])
    as_admin.post(f"/api/v1/export-templates/{t2}/default", json={"value": True})
    assert not as_admin.get(f"/api/v1/export-templates/{v2j['id']}").json()["isDefault"]
    a = as_admin.post(f"/api/v1/export-templates/{t2}/archive", json={"value": True}).json()
    assert a["archivedAt"] and not a["isDefault"]
    assert all(x["id"] != t2 for x in as_admin.get("/api/v1/export-templates").json())

    # Preview and download of the template file.
    pv = as_admin.get(f"/api/v1/export-templates/{t['id']}/preview").json()
    assert any(i["type"] == "heading" and i["text"] == "Executive Summary" for i in pv)
    dl = as_admin.get(f"/api/v1/export-templates/{t['id']}/download")
    assert dl.status_code == 200 and dl.headers["x-content-type-options"] == "nosniff"

    actions = {e.action for e in _audits(seeded)}
    expected = {"upload", "accept", "new_version", "activate", "set_default", "archive"}
    assert {f"export_template.{a}" for a in expected} <= actions


def _audits(seeded: Seeded) -> list[AuditEvent]:
    from yrfp.core.db import session_factory

    s = session_factory()()
    try:
        return list(s.execute(select(AuditEvent).order_by(AuditEvent.created_at)).scalars())
    finally:
        s.close()


def test_template_upload_validation_and_permissions(app, as_admin: TestClient, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    from tests.factories import docx

    r = _upload(as_admin, docx(macro=True), expect=400, filename="macro.docx")
    assert r["code"] == "upload_rejected"
    assert _upload(as_admin, b"%PDF-1.4 fake", expect=400, filename="x.pdf")["code"] == "upload_rejected"
    assert _upload(as_admin, samples.des_tms(), expect=400, businessDomain="XX")["code"] == "unknown_domain"

    member = user_client(app, seeded.member.email)  # team member: no manage_templates
    assert _upload(member, samples.des_tms(), expect=403)["code"] == "forbidden"
    manager = user_client(app, seeded.manager.email)  # manager: RSBM only, no manage_templates by default
    assert _upload(manager, samples.des_tms(), expect=403)

    # Sharing needs share_library_content; an RSBM template is invisible to a DES-only user.
    rsbm = _ready_template(as_admin, samples.rsbm_a11(), name="RSBM A1.1", businessDomain="RSBM", proposalTypeCodes=[])
    assert member.get(f"/api/v1/export-templates/{rsbm}").status_code == 404
    assert all(t["id"] != rsbm for t in member.get("/api/v1/export-templates").json())
    shared = as_admin.patch(f"/api/v1/export-templates/{rsbm}", json={"isShared": True}).json()
    assert shared["isShared"] and member.get(f"/api/v1/export-templates/{rsbm}").status_code == 200
    assert not member.get(f"/api/v1/export-templates/{rsbm}").json()["canManage"]


# ---------------------------------------------------------------------------------------------- export API


def test_readiness_blocks_and_override_is_permissioned_and_audited(
    app, as_admin: TestClient, export_gw: ExportGateway, seeded: Seeded
) -> None:  # type: ignore[no-untyped-def]
    tid = _ready_template(as_admin)
    rid = _rfp(as_admin)
    a = _section(as_admin, rid, "Redundancy", "Controllers shall be redundant.", requiredLevel="mandatory")
    b = _section(as_admin, rid, "Training", "Train twelve operators.", requiredLevel="good_to_have")
    _section(as_admin, rid, "Submission", "Submit two copies.", nodeRole="instruction")  # not a requirement
    _answer_and_approve(as_admin, a, "Dual redundant controllers with hot standby.", approve=False)

    rep = _readiness(as_admin, rid, templateId=tid)
    checks = {c["key"]: c for c in rep["checks"]}
    assert not rep["ready"] and rep["hardBlock"] is None
    assert checks["unanswered"]["count"] == 1 and checks["unanswered"]["items"][0]["name"] == "Training"
    assert checks["unapproved"]["count"] == 1 and checks["unapproved"]["blocking"]
    # Executive Summary etc. have no approved answers -> chapters "to be written" are empty.
    assert checks["missing_template_sections"]["count"] >= 1
    assert checks["unresolved_placeholders"]["count"] == 0
    values = {p["token"]: p["value"] for p in rep["placeholders"]}
    assert values["<<Customer>>"] == "Fictional Harbour Terminals" and values["<<RFQ No>>"] == "RFQ-0042"
    assert values["<<Prepared By>>"] == "Ada Admin"

    r = as_admin.post(f"/api/v1/rfps/{rid}/exports", json={"templateId": tid})
    assert r.status_code == 409 and r.json()["code"] == "export_blocked"
    manager = user_client(app, seeded.manager.email)
    as_admin.put(f"/api/v1/rfps/{rid}/members", json={"userId": str(seeded.manager.id), "role": "contributor"})
    r = manager.post(f"/api/v1/rfps/{rid}/exports", json={"templateId": tid, "override": {"reason": "Customer asked"}})
    assert r.status_code in (403, 404)  # manager is RSBM-only: cannot even see this DES RFP

    r = as_admin.post(
        f"/api/v1/rfps/{rid}/exports",
        json={"templateId": tid, "includePdf": True, "override": {"reason": "Draft for internal review only"}},
    )
    assert r.status_code == 202, r.text
    exp = as_admin.get(f"/api/v1/exports/{r.json()['id']}").json()
    assert exp["status"] == "ready" and exp["versionNo"] == 1 and exp["overrideReason"].startswith("Draft")
    assert exp["pdfStatus"] in ("ready", "unavailable", "failed") and "docx" in exp["downloads"]
    assert exp["stats"]["unanswered"] == 1 and exp["stats"]["unapprovedIncluded"] == 1
    assert exp["templateSha256"] and exp["outputSha256"]
    events = [e for e in _audits(seeded) if e.entity_type == "export"]
    override = next(e for e in events if e.action == "export.override")
    assert override.after is not None and override.after["bypassed"]["unanswered"] == 1
    assert override.after["reason"] == "Draft for internal review only"

    # Approve everything -> ready without override; the document has the answers and the RFP values.
    as_admin.post(f"/api/v1/sections/{a}/submit")
    as_admin.post(f"/api/v1/sections/{a}/approve", json={})
    _answer_and_approve(as_admin, b, "Five-day operator course for twelve operators at site.")
    rep = _readiness(as_admin, rid, templateId=tid)
    assert {c["key"]: c["count"] for c in rep["checks"]}["unapproved"] == 0
    # Chapters mapped to types without answers (e.g. Scope of Supply) are listed but do not block: they are written
    # from the content library and past proposals (Q-57).
    checks = {c["key"]: c for c in rep["checks"]}
    assert checks["missing_template_sections"]["count"] >= 1 and not checks["missing_template_sections"]["blocking"]
    assert rep["ready"], [c for c in rep["checks"] if c["blocking"]]
    r = as_admin.post(f"/api/v1/rfps/{rid}/exports", json={"templateId": tid, "includePdf": False})
    assert r.status_code == 202, r.text
    exp2 = as_admin.get(f"/api/v1/exports/{r.json()['id']}").json()
    assert exp2["versionNo"] == 2 and exp2["overrideReason"] is None and exp2["pdfStatus"] == "none"
    syn = exp2["stats"]["synthesis"]
    assert syn and syn[0]["status"] == "written" and syn[0]["answers"] == 2  # Executive Summary: all answers
    dl = as_admin.get(f"/api/v1/exports/{exp2['id']}/download?format=docx")
    assert dl.status_code == 200 and "attachment" in dl.headers["content-disposition"]
    doc = dt.load(dl.content)
    full = "\n".join(dt.para_text(p) for _, root in dt.all_story_roots(doc) for p in dt.paragraphs(root))
    assert "Five-day operator course" in full and "Fictional Harbour Terminals" in full and "<<" not in full
    assert "Synthesised from 2 approved answer(s)." in full
    assert "Submit two copies." not in full  # instructions are not requirements
    pv = as_admin.get(f"/api/v1/exports/{exp2['id']}/preview").json()
    assert any(i["type"] == "heading" and i["text"].endswith("Training") for i in pv)
    hist = as_admin.get(f"/api/v1/rfps/{rid}/exports").json()
    assert [h["versionNo"] for h in hist] == [2, 1]
    # The snapshot records which answer versions went out.
    from yrfp.core.db import session_factory

    s = session_factory()()
    try:
        row = s.get(Export, __import__("uuid").UUID(exp2["id"]))
        assert row is not None
        reqs = [i for i in row.snapshot["requirements"] if not i["group"]]
        assert {i["name"]: i["responseVersion"] for i in reqs} == {"Redundancy": 1, "Training": 1}
    finally:
        s.close()


def test_member_cannot_export_or_download(app, as_admin: TestClient, export_gw: ExportGateway, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    tid = _ready_template(as_admin)
    rid = _rfp(as_admin)
    a = _section(as_admin, rid, "Redundancy", "Controllers shall be redundant.")
    _answer_and_approve(as_admin, a, "Yes, dual redundant.")
    r = as_admin.post(
        f"/api/v1/rfps/{rid}/exports", json={"templateId": tid, "override": {"reason": "Testing the permission"}}
    )
    eid = r.json()["id"]
    as_admin.put(f"/api/v1/rfps/{rid}/members", json={"userId": str(seeded.member.id), "role": "contributor"})
    member = user_client(app, seeded.member.email)
    assert member.get(f"/api/v1/rfps/{rid}/exports").status_code == 200  # can see the history
    assert member.get(f"/api/v1/exports/{eid}/download").status_code == 403
    r = member.post(f"/api/v1/rfps/{rid}/exports", json={"templateId": tid})
    assert r.status_code == 403
    assert not member.get(f"/api/v1/rfps/{rid}/export/options").json()["canExport"]
    assert member.delete(f"/api/v1/exports/{eid}").status_code == 403


def test_template_domain_isolation_for_exports(as_admin: TestClient, export_gw: ExportGateway) -> None:
    rsbm = _ready_template(as_admin, samples.rsbm_a11(), name="RSBM A1.1", businessDomain="RSBM", proposalTypeCodes=[])
    des = _ready_template(as_admin)
    rid = _rfp(as_admin)
    opts = as_admin.get(f"/api/v1/rfps/{rid}/export/options").json()
    assert [t["id"] for t in opts["templates"]] == [des] and opts["templates"][0]["suggested"]
    rep = _readiness(as_admin, rid, templateId=rsbm)
    assert rep["hardBlock"] and not rep["ready"]
    r = as_admin.post(f"/api/v1/rfps/{rid}/exports", json={"templateId": rsbm, "override": {"reason": "x" * 12}})
    assert r.status_code == 409 and r.json()["code"] == "export_not_possible"  # not overridable
    as_admin.patch(f"/api/v1/export-templates/{rsbm}", json={"isShared": True})
    opts = as_admin.get(f"/api/v1/rfps/{rid}/export/options").json()
    assert {t["id"] for t in opts["templates"]} == {des, rsbm}


def test_questionnaire_fill_in_place(as_admin: TestClient, export_gw: ExportGateway, db: Session) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Technical"
    ws.append(["Fictional Harbour Terminals — technical questionnaire"])
    ws.append(["Clause", "Requirement", "Bidder's response", "Compliance (C/D)"])
    ws.append(["5.1", "The system shall have redundant controllers.", None, None])
    ws.append(["5.2", "Operator training for twelve operators shall be provided.", None, None])
    ws.append(["", "Signed for the bidder: ____________", None, None])
    other = wb.create_sheet("Old customer")
    other.append(["Confidential", "another project"])
    other.sheet_state = "hidden"
    buf = io.BytesIO()
    wb.save(buf)
    rid = _rfp(as_admin, files=[("questionnaire.xlsx", buf.getvalue())])
    f = db.execute(select(RfpFile).where(RfpFile.rfp_id == __import__("uuid").UUID(rid))).scalar_one()
    a = _section(as_admin, rid, "Redundancy", "The system shall have redundant controllers.", number="5.1")
    b = _section(as_admin, rid, "Training", "Operator training for twelve operators shall be provided.", number="5.2")
    for sid in (a, b):
        s = db.get(Section, __import__("uuid").UUID(sid))
        assert s is not None
        s.source_file_id, s.source_page_from = f.id, 1
    db.commit()
    _answer_and_approve(as_admin, a, "=Yes, dual redundant controllers.")  # formula-like text must stay text
    _answer_and_approve(as_admin, b, "Five-day course at site.")
    opts = as_admin.get(f"/api/v1/rfps/{rid}/export/options").json()
    assert opts["questionnaires"] == [{"fileId": str(f.id), "filename": "questionnaire.xlsx", "requirements": 2}]
    rep = _readiness(as_admin, rid, kind="questionnaire", fileId=str(f.id))
    assert rep["ready"], rep
    r = as_admin.post(f"/api/v1/rfps/{rid}/exports", json={"kind": "questionnaire", "fileId": str(f.id)})
    assert r.status_code == 202, r.text
    exp = as_admin.get(f"/api/v1/exports/{r.json()['id']}").json()
    assert exp["status"] == "ready" and exp["downloads"] == ["xlsx"], exp
    assert exp["stats"]["responsesFilled"] == 2 and exp["stats"]["hiddenSheetsRemoved"] == ["Old customer"]
    dl = as_admin.get(f"/api/v1/exports/{exp['id']}/download?format=xlsx")
    assert dl.status_code == 200 and "%28filled%20v1%29" in dl.headers["content-disposition"]
    out = openpyxl.load_workbook(io.BytesIO(dl.content))
    assert out.sheetnames == ["Technical"]
    sheet = out["Technical"]
    assert sheet["C3"].value == "'=Yes, dual redundant controllers." and sheet["C4"].value == "Five-day course at site."
    assert sheet["B5"].value == "Signed for the bidder: ____________"  # sign-off block untouched
    assert sheet["A2"].value == "Clause" and sheet["D2"].value == "Compliance (C/D)"


def test_publish_regenerate_delete(as_admin: TestClient, export_gw: ExportGateway, db: Session, seeded: Seeded) -> None:
    tid = _ready_template(as_admin)
    rid = _rfp(as_admin)
    a = _section(as_admin, rid, "Redundancy", "Controllers shall be redundant.")
    _answer_and_approve(as_admin, a, "Yes, dual redundant.")
    r = as_admin.post(
        f"/api/v1/rfps/{rid}/exports", json={"templateId": tid, "override": {"reason": "Synthesis chapters empty"}}
    )
    eid = r.json()["id"]
    pub = as_admin.post(f"/api/v1/exports/{eid}/publish", json={"name": "Jetty TMS proposal"})
    assert pub.status_code == 201, pub.text
    assert pub.json()["approval"] == "draft"
    item = db.execute(select(LibraryItem).where(LibraryItem.name == "Jetty TMS proposal")).scalar_one()
    assert item.source == "rfp_publish" and item.file_type == "docx"
    assert as_admin.post(f"/api/v1/exports/{eid}/publish", json={}).status_code == 409
    regen = as_admin.post(f"/api/v1/exports/{eid}/regenerate", json={"override": {"reason": "Same as before."}})
    assert regen.status_code == 202, regen.text
    assert regen.json()["versionNo"] == 2
    _section(as_admin, rid, "Spare parts", "Two years of spares.")  # a new unanswered requirement blocks again
    assert as_admin.post(f"/api/v1/exports/{eid}/regenerate", json={}).status_code == 409
    assert as_admin.delete(f"/api/v1/exports/{eid}").status_code == 204
    assert [e["versionNo"] for e in as_admin.get(f"/api/v1/rfps/{rid}/exports").json()] == [2]
    assert as_admin.get(f"/api/v1/exports/{eid}").status_code == 404
    actions = [e.action for e in _audits(seeded) if e.entity_type == "export"]
    assert "export.delete" in actions and "library.publish_export" in actions and "export.download" not in actions


def test_export_without_response_chapter_keeps_option_on_regenerate(
    as_admin: TestClient, export_gw: ExportGateway
) -> None:
    tid = _ready_template(as_admin)
    assert as_admin.get(f"/api/v1/export-templates/{tid}/manifest").json()["settings"]["includeResponses"] is True
    rid = _rfp(as_admin)
    _answer_and_approve(as_admin, _section(as_admin, rid, "Redundancy", "Controllers shall be redundant."), "Dual.")
    r = as_admin.post(
        f"/api/v1/rfps/{rid}/exports",
        json={"templateId": tid, "includeResponses": False, "override": {"reason": "Narrative proposal only"}},
    )
    assert r.status_code == 202, r.text
    exp = as_admin.get(f"/api/v1/exports/{r.json()['id']}").json()
    assert exp["status"] == "ready" and exp["options"]["includeResponses"] is False
    assert exp["stats"]["responseChapter"] == "not included"
    regen = as_admin.post(f"/api/v1/exports/{exp['id']}/regenerate", json={"override": {"reason": "Same again."}})
    assert regen.status_code == 202 and regen.json()["options"]["includeResponses"] is False


def test_ai_off_keeps_template_text(as_admin: TestClient, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from yrfp.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ai_enabled", False)
    tid = _ready_template(as_admin)
    rid = _rfp(as_admin)
    a = _section(as_admin, rid, "Redundancy", "Controllers shall be redundant.")
    _answer_and_approve(as_admin, a, "Yes, dual redundant.")
    rep = _readiness(as_admin, rid, templateId=tid)
    assert any("AI is switched off" in w for w in rep["warnings"]) and not rep["aiEnabled"]
    r = as_admin.post(f"/api/v1/rfps/{rid}/exports", json={"templateId": tid, "override": {"reason": "AI is off."}})
    exp = as_admin.get(f"/api/v1/exports/{r.json()['id']}").json()
    assert exp["status"] == "ready"
    assert {s["status"] for s in exp["stats"]["synthesis"]} == {"kept template text"}


# ---------------------------------------------------------------------------------------------- D-091 / D-092


def _past_proposal() -> bytes:
    """A fictional past proposal shaped like a TLS proposal: cover with a revision table, chapters with content."""
    from docx import Document

    doc = Document()
    doc.add_paragraph("Terminal Management System for Harbourline Terminal Upgrade Project", style="Title")
    doc.add_paragraph("Customer Name: Harbourline Terminal   Yokogawa Ref: TLS-99-01-001")
    t = doc.add_table(rows=3, cols=4)
    for i, h in enumerate(("A1", "1 Oct 2025", "Revised Proposal", "Jane Example")):
        t.rows[0].cells[i].text = h
    for i, h in enumerate(("A0", "1 Sep 2025", "Initial Issue", "John Example")):
        t.rows[1].cells[i].text = h
    for i, h in enumerate(("REV No.", "DATE", "Document Status", "Prepared By")):
        t.rows[2].cells[i].text = h
    doc.add_paragraph("Executive Summary", style="Heading 1")
    doc.add_paragraph("Introduction", style="Heading 2")
    doc.add_paragraph("Harbourline Terminal asked Yokogawa for eight loading bays.")
    doc.add_paragraph("Scope of Supply", style="Heading 1")
    doc.add_paragraph("Hardware", style="Heading 2")
    doc.add_paragraph("Two servers and eight batch controllers for Harbourline Terminal.")
    doc.add_paragraph("Training", style="Heading 2")
    doc.add_paragraph("Five days of operator training.")
    doc.add_paragraph("Responsibility Matrix (Internal Use Only)", style="Heading 2")
    doc.add_paragraph("Internal split between affiliates.")
    doc.add_paragraph("Commercial", style="Heading 1")
    doc.add_paragraph("Price summary: USD 1,000,000.")
    doc.add_paragraph("TMS Solution Overview", style="Heading 1")
    doc.add_paragraph("Order Management", style="Heading 2")
    doc.add_paragraph("The order management module validates every loading order.")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_template_from_past_proposal_keeps_structure_and_removes_project_content() -> None:
    from yrfp.export import skeleton

    out, stats = skeleton.from_docx(
        _past_proposal(),
        replacements={
            "Terminal Management System for Harbourline Terminal Upgrade Project": "<<Tender Title>>",
            "Harbourline Terminal": "<<Customer>>",
            "TLS-99-01-001": "<<Yokogawa Ref>>",
        },
        keep_chapters=["TMS Solution Overview"],
    )
    assert stats["dropped"] == ["Responsibility Matrix (Internal Use Only)", "Commercial"]
    assert stats["kept"] == ["TMS Solution Overview"] and stats["revisionTables"] == 1
    doc = dt.load(out)
    full = "\n".join(dt.para_text(p) for _, r in dt.all_story_roots(doc) for p in dt.paragraphs(r))
    gone_texts = ("Harbourline", "eight loading bays", "USD 1,000,000", "Internal split", "Jane Example", "John E")
    for gone in gone_texts:
        assert gone not in full, gone
    assert "The order management module validates every loading order." in full  # standard chapter kept
    assert "[Write the 'Hardware' section for <<Customer>>.]" in full
    assert "<<Tender Title>>" in full and "<<Prepared By>>" in full and "<<Revision>>" in full
    assert len(doc.tables[0].rows) == 2  # header + one placeholder row
    # Depth 2: chapters and sub-chapters are manifest units; leaf units with an instruction are written from answers.
    a = analyse(out, depth=2)
    units = {(s.heading_level, s.heading_text): s.fill_mode for s in a.sections}
    assert units[(1, "Scope of Supply")] == "keep" and units[(2, "Hardware")] == "synthesise"
    assert units[(2, "Training")] == "synthesise" and (2, "Order Management") in units
    hardware = next(s for s in a.sections if s.heading_text == "Hardware")
    assert "scope" in hardware.requirement_types  # mapped from the parent chapter


def test_depth_two_render_writes_sub_chapters_and_excludes_with_children() -> None:
    from yrfp.export import skeleton

    out, _ = skeleton.from_docx(_past_proposal(), replacements={"Harbourline Terminal": "<<Customer>>"})
    a = analyse(out, depth=2)
    ordinal = {s.heading_text: s.ordinal for s in a.sections}
    inp = RenderInput(
        template=out,
        sections=[
            ManifestSection(s.ordinal, s.heading_text, s.fill_mode, s.heading_text == "Executive Summary")
            for s in a.sections
        ],
        placeholders={
            "<<Customer>>": "Fictional Port",
            "<<Tender Title>>": "T",
            "<<Yokogawa Ref>>": "R",
            "<<Revision>>": "A",
            "<<Date>>": "D",
            "<<Prepared By>>": "P",
            "<<Checked By>>": "C",
            "<<Approved By>>": "Ap",
        },
        boilerplate=[b["text"] for b in a.boilerplate],
        styles=a.styles,
        requirements=REQS,
        synthesised={ordinal["Hardware"]: ["Two redundant servers are supplied."]},
        depth=2,
    )
    doc = dt.load(render(inp).data)
    heads = [h.text for h in dt.headings(doc, dt.style_info(doc))]
    assert "Executive Summary" not in heads and "Introduction" not in heads  # excluded with its sub-chapter
    texts = [p.text for p in doc.paragraphs]
    i = texts.index("Hardware")
    assert texts[i + 1] == "Two redundant servers are supplied."
    assert not any(t.startswith("[Write") for t in texts)


def test_parse_toc_of_a_pdf_proposal() -> None:
    from yrfp.export.skeleton import parse_toc

    toc = parse_toc(
        "1 EXECUTIVE SUMMARY ......................... 5\n2.1 BLEND RATIO CONTROL AND MONITORING ...... 12\n"
        "7.2.1 Introduction to Yokogawa Centum VP .......... 51\nnot a toc line\n"
    )
    assert toc == [(1, "Executive Summary"), (2, "Blend Ratio Control and Monitoring"),
                   (3, "Introduction to Yokogawa Centum VP")]  # fmt: skip


def test_chapters_use_library_passages_without_answers(
    as_admin: TestClient, export_gw: ExportGateway, seeded: Seeded
) -> None:
    from tests.test_library import TMS_DOC, upload

    upload(as_admin, [("TMS brochure.pdf", TMS_DOC)], approve=True, proposalTypes=["DES-TMS"])
    tid = _ready_template(as_admin)
    rid = _rfp(as_admin)
    r = as_admin.post(f"/api/v1/rfps/{rid}/exports", json={"templateId": tid, "includePdf": False})
    assert r.status_code == 202, r.text  # no requirements at all: nothing blocks
    exp = as_admin.get(f"/api/v1/exports/{r.json()['id']}").json()
    synth = {s["chapter"]: s for s in exp["stats"]["synthesis"]}
    assert synth["Executive Summary"]["status"] == "written" and synth["Executive Summary"]["answers"] == 0
    assert any("TMS brochure" in x for x in synth["Executive Summary"]["library"])
    calls = [c for c in export_gw.requests if c.get("skill") == "export-synthesise"]
    labels = {d["label"] for d in calls[0]["documents"]}
    assert labels == {"LIBRARY"} and "OTHER customers" in calls[0]["system"]
