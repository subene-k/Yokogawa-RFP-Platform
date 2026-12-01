"""Fictional test documents (no customer material is ever used in tests)."""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any

from fastapi.testclient import TestClient

PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"
EXE = b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 200
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504


def docx(*, macro: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w:document>Fictional tender scope</w:document>")
        if macro:
            z.writestr("word/vbaProject.bin", b"\x00macro")
    return buf.getvalue()


def create_rfp(
    client: TestClient,
    *,
    domain: str = "DES",
    files: list[tuple[str, bytes]] | None = None,
    expect: int = 201,
    types: list[str] | None = None,
    **fields: Any,
) -> dict[str, Any]:
    """Create an RFP. ``types`` sends proposal types (current UI); otherwise the Phase 2 ``businessDomain`` form."""
    base: dict[str, Any] = {"proposalTypes": types} if types is not None else {"businessDomain": domain}
    data = {"title": "Fictional Terminal Automation Tender", **base, **fields}
    multipart = [("files", (name, content, "application/octet-stream")) for name, content in (files or [])]
    r = client.post("/api/v1/rfps", data={"data": json.dumps(data)}, files=multipart or None)
    assert r.status_code == expect, r.text
    return r.json()  # type: ignore[no-any-return]


# ---------------------------------------------------------------- Phase 3 document builders (fictional content)


def text_pdf(pages: list[str]) -> bytes:
    """Minimal valid PDF with one text page per entry (blank string = page without a text layer)."""
    objects: list[bytes] = []
    kids = []
    n = len(pages)
    # 1: catalog, 2: pages, 3: font, then per page: page obj + content obj
    for i, text in enumerate(pages):
        page_id, content_id = 4 + 2 * i, 5 + 2 * i
        kids.append(f"{page_id} 0 R")
        lines = text.split("\n") if text else []
        ops = ["BT", "/F1 11 Tf", "14 TL", "72 750 Td"]
        for ln in lines:
            safe = ln.replace("\\", "\\\\").replace("(", r"\(").replace(")", r"\)")
            ops.append(f"({safe}) Tj T*")
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        objects.append(
            f"{page_id} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >> endobj\n".encode()
        )
        objects.append(
            f"{content_id} 0 obj << /Length {len(stream)} >> stream\n".encode() + stream + b"\nendstream endobj\n"
        )
    head = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        f"2 0 obj << /Type /Pages /Kids [{' '.join(kids)}] /Count {n} >> endobj\n".encode(),
        b"3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    body = b"%PDF-1.4\n"
    offsets = []
    for obj in head + objects:
        offsets.append(len(body))
        body += obj
    xref = len(body)
    body += f"xref\n0 {len(offsets) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        body += f"{off:010d} 00000 n \n".encode()
    body += f"trailer << /Size {len(offsets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return body


def rich_docx() -> bytes:
    import docx as _docx

    d = _docx.Document()
    d.add_heading("1 Scope of Supply", level=1)
    d.add_paragraph("The Contractor shall supply a terminal automation system for 5 loading bays.")
    d.add_heading("2 Standards", level=1)
    d.add_paragraph("The system shall comply with IEC 61508 and ISO 9001.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Item", "Quantity"
    t.cell(1, 0).text, t.cell(1, 1).text = "Loading arm", "5"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def xlsx_with_hidden_sheet() -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Compliance"
    ws.append(["Clause", "Requirement", "Status"])
    ws.append(["5.1", "Fault tolerant design", "C"])
    hidden = wb.create_sheet("Other customer")
    hidden.append(["Confidential", "other project data"])
    hidden.sheet_state = "hidden"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def zip_of(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


def eml_with_attachment() -> bytes:
    from email.message import EmailMessage

    msg = EmailMessage()
    msg["Subject"] = "Tender clarification No. 2"
    msg["From"] = "buyer@port.example"
    msg["To"] = "bids@example.com"
    msg.set_content("Please note the revised submission deadline of 15 January 2027.")
    msg.add_attachment(
        text_pdf(["Addendum 2: deadline extended."]), maintype="application", subtype="pdf", filename="Addendum 2.pdf"
    )
    return bytes(msg)
