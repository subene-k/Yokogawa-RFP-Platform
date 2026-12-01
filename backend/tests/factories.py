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
    **fields: Any,
) -> dict[str, Any]:
    data = {"title": "Fictional Terminal Automation Tender", "businessDomain": domain, **fields}
    multipart = [("files", (name, content, "application/octet-stream")) for name, content in (files or [])]
    r = client.post("/api/v1/rfps", data={"data": json.dumps(data)}, files=multipart or None)
    assert r.status_code == expect, r.text
    return r.json()  # type: ignore[no-any-return]
