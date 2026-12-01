"""Phase 3: parsers, safe unpacking and the processing pipeline (AI disabled here; see test_summary.py)."""

from __future__ import annotations

import io
import zipfile
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import Seeded, login
from tests.factories import (
    EXE,
    create_rfp,
    eml_with_attachment,
    rich_docx,
    text_pdf,
    xlsx_with_hidden_sheet,
    zip_of,
)
from yrfp.core.config import get_settings
from yrfp.ingestion import parsers, tools
from yrfp.ingestion.unpack import UnpackError, unpack_eml, unpack_msg, unpack_zip
from yrfp.models import DocumentPage, RfpFile

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504

# ---------------------------------------------------------------- parsers (unit)


def test_pdf_pages_and_pages_without_text() -> None:
    r = parsers.parse_pdf(
        io.BytesIO(text_pdf(["Section 1 Scope of work for the terminal", "", "Section 3 Testing"])), 100
    )
    assert [p.text[:9] for p in r.pages] == ["Section 1", "", "Section 3"]
    assert r.image_pages == [2] and r.flags["pagesWithoutText"] == [2]
    assert parsers.render_pdf_page_png(io.BytesIO(text_pdf(["x"])), 1).startswith(b"\x89PNG")


def test_pdf_damaged() -> None:
    with pytest.raises(parsers.ParseError):
        parsers.parse_pdf(io.BytesIO(b"%PDF-1.4 broken"), 10)


def test_docx_headings_tables_and_chunking() -> None:
    r = parsers.parse_docx(io.BytesIO(rich_docx()), page_chars=80)
    joined = "\n".join(p.text for p in r.pages)
    assert "terminal automation system" in joined and "Loading arm | 5" in joined
    assert r.pages[0].label == "1 Scope of Supply" and any(p.label == "2 Standards" for p in r.pages)


def test_xlsx_hidden_sheets_are_not_extracted() -> None:
    r = parsers.parse_xlsx(io.BytesIO(xlsx_with_hidden_sheet()))
    assert [p.label for p in r.pages] == ["Compliance"] and "Fault tolerant design | C" in r.pages[0].text
    assert r.flags["hiddenSheets"] == ["Other customer"]
    assert "other project data" not in r.pages[0].text


def test_text_chunking_and_encoding() -> None:
    r = parsers.parse_text(io.BytesIO("Café one.\n\nTwo.".encode("cp1252")), page_chars=4000)
    assert r.pages[0].text == "Café one.\nTwo."


# ---------------------------------------------------------------- unpacking (unit)


def test_zip_unpack_and_guards() -> None:
    s = get_settings()
    data = zip_of({"docs/spec.pdf": text_pdf(["x"]), "../escape.txt": b"nope"})
    r = unpack_zip(io.BytesIO(data), s)
    assert [m.name for m in r.members] == ["spec.pdf"]
    assert r.skipped == [{"name": "../escape.txt", "reason": "unsafe path"}]

    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("zeros.txt", b"\x00" * 5_000_000)
    with pytest.raises(UnpackError, match="decompression bomb"):
        unpack_zip(bomb, s)

    many = zip_of({f"f{i}.txt": b"x" for i in range(s.unpack_max_members + 1)})
    with pytest.raises(UnpackError, match="more than"):
        unpack_zip(io.BytesIO(many), s)


def test_eml_body_and_attachments() -> None:
    r = unpack_eml(io.BytesIO(eml_with_attachment()))
    assert "Subject: Tender clarification No. 2" in (r.body_text or "") and "15 January 2027" in (r.body_text or "")
    assert [m.name for m in r.members] == ["Addendum 2.pdf"]


def test_msg_properties_and_attachments() -> None:
    """Outlook .msg read through olefile's interface (a fake OLE object stands in for a real message)."""
    streams = {
        "__substg1.0_0037001F": "Re: Sitra terminal".encode("utf-16-le"),
        "__substg1.0_1000001F": "See attached query list.".encode("utf-16-le"),
        "__attach_version1.0_#00000000/__substg1.0_3707001F": "Queries.xlsx".encode("utf-16-le"),
        "__attach_version1.0_#00000000/__substg1.0_37010102": b"PK\x03\x04data",
    }

    class FakeOle:
        def __init__(self, _f: object) -> None: ...
        def exists(self, name: str) -> bool:
            return name in streams

        def openstream(self, name: str) -> io.BytesIO:
            return io.BytesIO(streams[name])

        def listdir(self) -> list[list[str]]:
            return [n.split("/") for n in streams]

        def close(self) -> None: ...

    r = unpack_msg(io.BytesIO(OLE), ole_factory=FakeOle)
    assert r.body_text == "Subject: Re: Sitra terminal\n\nSee attached query list."
    assert [(m.name, m.data) for m in r.members] == [("Queries.xlsx", b"PK\x03\x04data")]


# ---------------------------------------------------------------- pipeline through the API


def _files(db: Session, rfp_id: str) -> dict[str, RfpFile]:
    db.expire_all()
    return {f.filename: f for f in db.execute(select(RfpFile).where(RfpFile.rfp_id == rfp_id)).scalars()}


def test_upload_is_processed_with_children_and_skips(as_admin: TestClient, db: Session) -> None:
    bundle = zip_of({"Appendix A.docx": rich_docx(), "tool.exe": EXE, "Prices.xlsx": xlsx_with_hidden_sheet()})
    rfp = create_rfp(
        as_admin,
        files=[
            ("Spec.pdf", text_pdf(["1 Scope\nThe Contractor shall supply...", "2 Testing"])),
            ("Bundle.zip", bundle),
        ],
    )["rfp"]
    files = _files(db, rfp["id"])
    assert files["Spec.pdf"].parse_status == "parsed" and files["Spec.pdf"].page_count == 2
    z = files["Bundle.zip"]
    assert z.parse_status == "parsed" and z.flags["unpacked"] == 2
    assert z.flags["skippedMembers"][0]["name"] == "tool.exe"
    child = files["Appendix A.docx"]
    assert child.parent_file_id == z.id and child.parse_status == "parsed" and child.role == "tender_file"
    assert files["Prices.xlsx"].flags["hiddenSheets"] == ["Other customer"]

    detail = as_admin.get(f"/api/v1/rfps/{rfp['id']}").json()
    by_name = {f["filename"]: f for f in detail["files"]}
    assert by_name["Appendix A.docx"]["parentFileId"] == str(z.id) and by_name["Spec.pdf"]["pageCount"] == 2
    page = as_admin.get(f"/api/v1/rfps/{rfp['id']}/files/{files['Spec.pdf'].id}/pages/1").json()
    assert page["text"].startswith("1 Scope") and page["pageCount"] == 2 and page["source"] == "text"
    assert as_admin.get(f"/api/v1/rfps/{rfp['id']}/files/{files['Spec.pdf'].id}/pages/9").status_code == 404

    summary = as_admin.get(f"/api/v1/rfps/{rfp['id']}/summary").json()
    assert summary["aiEnabled"] is False and summary["status"] == "none"
    assert summary["processing"]["filesTotal"] == 4 and summary["processing"]["filesPending"] == 0
    assert summary["processing"]["latestJob"]["status"] == "succeeded"


def test_email_upload_creates_body_page_and_attachment(as_admin: TestClient, db: Session) -> None:
    rfp = create_rfp(as_admin, files=[("Spec.pdf", text_pdf(["Scope"])), ("Clarification.eml", eml_with_attachment())])[
        "rfp"
    ]
    files = _files(db, rfp["id"])
    mail = files["Clarification.eml"]
    assert mail.page_count == 1 and files["Addendum 2.pdf"].parent_file_id == mail.id
    body = db.execute(select(DocumentPage.text).where(DocumentPage.file_id == mail.id)).scalar_one()
    assert "revised submission deadline" in body


def test_legacy_format_without_converter_is_reported(as_admin: TestClient, db: Session, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(tools, "tool_available", lambda cmd: False)
    rfp = create_rfp(as_admin, files=[("Spec.pdf", text_pdf(["Scope"])), ("Old.doc", OLE)])["rfp"]
    old = _files(db, rfp["id"])["Old.doc"]
    assert old.parse_status == "unsupported" and "converter is not installed" in (old.parse_error or "")


def test_ocr_unavailable_is_flagged_and_ocr_used_when_available(as_admin: TestClient, db: Session, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(tools, "tool_available", lambda cmd: False)
    rfp = create_rfp(as_admin, files=[("Scan.pdf", text_pdf(["", "Typed page with text layer"]))])["rfp"]
    scan = _files(db, rfp["id"])["Scan.pdf"]
    assert scan.flags["pagesWithoutText"] == [1] and scan.flags["ocrUnavailable"] is True and scan.ocr_pages == 0

    monkeypatch.setattr(tools, "tool_available", lambda cmd: True)
    monkeypatch.setattr(tools, "ocr_png", lambda png, s: "TANK FARM LAYOUT - DRAWING 4")
    rfp2 = create_rfp(as_admin, files=[("Scan.pdf", text_pdf(["", "x" * 40]))])["rfp"]
    scan2 = _files(db, rfp2["id"])["Scan.pdf"]
    page1 = db.execute(
        select(DocumentPage).where(DocumentPage.file_id == scan2.id, DocumentPage.page_no == 1)
    ).scalar_one()
    assert scan2.ocr_pages == 1 and page1.source == "ocr" and page1.text == "TANK FARM LAYOUT - DRAWING 4"


def test_reprocess_is_idempotent(as_admin: TestClient, db: Session) -> None:
    rfp = create_rfp(as_admin, files=[("Spec.pdf", text_pdf(["Scope"])), ("B.zip", zip_of({"a.docx": rich_docx()}))])[
        "rfp"
    ]
    r = as_admin.post(f"/api/v1/rfps/{rfp['id']}/reprocess")
    assert r.status_code == 202 and r.json()["filesPending"] == 0
    live = [f for f in _files(db, rfp["id"]).values() if f.removed_at is None]
    assert sorted(f.filename for f in live) == ["B.zip", "Spec.pdf", "a.docx"]  # child recreated, not duplicated
    spec = next(f for f in live if f.filename == "Spec.pdf")
    assert db.execute(select(DocumentPage).where(DocumentPage.file_id == spec.id)).scalars().all().__len__() == 1


def test_processing_endpoints_respect_access(app, as_admin: TestClient, seeded: Seeded, db: Session) -> None:  # type: ignore[no-untyped-def]
    rfp = create_rfp(as_admin, domain="DES", files=[("Spec.pdf", text_pdf(["Scope"]))])["rfp"]
    fid = rfp["files"][0]["id"]
    with TestClient(app, headers={"X-Requested-With": "yrfp"}) as manager:  # RSBM only
        login(manager, seeded.manager.email)
        assert manager.get(f"/api/v1/rfps/{rfp['id']}/files/{fid}/pages/1").status_code == 404
        assert manager.get(f"/api/v1/rfps/{rfp['id']}/summary").status_code == 404
        assert manager.post(f"/api/v1/rfps/{rfp['id']}/reprocess").status_code == 404
    as_admin.put(f"/api/v1/rfps/{rfp['id']}/members", json={"userId": str(seeded.member.id), "role": "contributor"})
    with TestClient(app, headers={"X-Requested-With": "yrfp"}) as member:
        login(member, seeded.member.email)
        assert member.get(f"/api/v1/rfps/{rfp['id']}/files/{fid}/pages/1").status_code == 200
        assert member.post(f"/api/v1/rfps/{rfp['id']}/reprocess").json()["code"] == "not_rfp_manager"


def test_tools_report_missing_binaries(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    s = SimpleNamespace(
        tesseract_cmd="definitely-not-installed-xyz",
        soffice_cmd="definitely-not-installed-xyz",
        conversion_timeout_seconds=5,
    )
    assert tools.tool_available("definitely-not-installed-xyz") is False
    with pytest.raises(FileNotFoundError):
        tools.ocr_png(b"", s)  # type: ignore[arg-type]
    with pytest.raises(FileNotFoundError):
        tools.convert_legacy(b"", "doc", "docx", s)  # type: ignore[arg-type]
