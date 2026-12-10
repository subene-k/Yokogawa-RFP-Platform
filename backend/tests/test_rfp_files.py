"""Phase 2: RFP files (Assets tab), upload validation, malware scanning and downloads."""

from __future__ import annotations

import io
import socket
import struct
import threading
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tests.conftest import Seeded, login
from tests.factories import EXE, OLE, PDF, create_rfp, docx
from yrfp.core.config import Settings, get_settings
from yrfp.files import scanner
from yrfp.files.validation import UploadRejected, detect, safe_filename
from yrfp.models import AuditEvent, RfpFile


def _upload(c: TestClient, rid: str, files: list[tuple[str, bytes]], **form: str) -> dict:  # type: ignore[type-arg]
    r = c.post(f"/api/v1/rfps/{rid}/files", data=form, files=[("files", (n, b, "x/y")) for n, b in files])
    return {"status": r.status_code, **r.json()}


# ---------------------------------------------------------------- validation (unit)


@pytest.mark.parametrize(
    ("name", "content", "ok"),
    [
        ("a.pdf", PDF, True),
        ("a.docx", docx(), True),
        ("a.doc", OLE, True),
        ("a.msg", OLE, True),
        ("notes.txt", "Café – UTF-8".encode(), True),  # noqa: RUF001 (deliberate non-ASCII)
        ("a.pdf", EXE, False),  # executable renamed to .pdf
        ("a.docx", PDF, False),  # extension / content mismatch
        ("a.docx", docx(macro=True), False),  # macro-enabled
        ("a.exe", EXE, False),
        ("a.html", b"<script>", False),
        ("noext", PDF, False),
        ("a.txt", b"abc\x00def", False),
        ("a.xlsx", docx(), False),  # a .docx container renamed .xlsx
    ],
)
def test_detect(name: str, content: bytes, ok: bool) -> None:
    if ok:
        assert detect(name, io.BytesIO(content)).file_type == name.rsplit(".", 1)[-1]
    else:
        with pytest.raises(UploadRejected):
            detect(name, io.BytesIO(content))


def test_safe_filename_strips_paths_and_control_chars() -> None:
    assert safe_filename("..\\..\\windows/system32/evil\x00.pdf") == "evil.pdf"
    assert safe_filename("   ") == "file"


# ---------------------------------------------------------------- files API


def test_add_files_role_update_lock_and_remove(as_admin: TestClient, db: Session) -> None:
    rfp = create_rfp(as_admin)["rfp"]  # no files yet
    first = _upload(as_admin, rfp["id"], [("spec.pdf", PDF), ("faq.docx", docx())], role="reference_only")
    assert first["status"] == 201
    assert [(f["filename"], f["role"]) for f in first["files"]] == [
        ("spec.pdf", "main"),
        ("faq.docx", "reference_only"),
    ]
    main_id, other_id = first["files"][0]["id"], first["files"][1]["id"]
    base = f"/api/v1/rfps/{rfp['id']}/files"

    upd = as_admin.patch(
        f"{base}/{other_id}",
        json={
            "role": "knowledge_base",
            "includeInExtraction": True,
            "note": "Pre-bid clarification",
            "superseded": True,
        },
    ).json()
    assert upd["role"] == "knowledge_base" and upd["includeInExtraction"] and upd["supersededAt"]
    assert as_admin.patch(f"{base}/{main_id}", json={"role": "tender_file"}).json()["code"] == "main_file_locked"
    assert as_admin.delete(f"{base}/{main_id}").json()["code"] == "main_file_locked"
    assert as_admin.patch(f"{base}/{main_id}", json={"role": "main"}).status_code == 422  # main is not assignable

    assert as_admin.delete(f"{base}/{other_id}").status_code == 204
    assert [f["filename"] for f in as_admin.get(f"/api/v1/rfps/{rfp['id']}").json()["files"]] == ["spec.pdf"]
    assert db.execute(select(RfpFile.removed_at).where(RfpFile.id == other_id)).scalar_one() is not None
    actions = set(db.execute(select(AuditEvent.action)).scalars())
    assert {"rfp.file_add", "rfp.file_update", "rfp.file_remove"} <= actions


def test_rejected_uploads_are_reported_and_audited(as_admin: TestClient, db: Session) -> None:
    rfp = create_rfp(as_admin, files=[("spec.pdf", PDF)])["rfp"]
    res = _upload(as_admin, rfp["id"], [("bad.pdf", EXE), ("empty.txt", b"")])
    assert res["status"] == 201 and res["files"] == []
    assert {r["filename"] for r in res["rejectedFiles"]} == {"bad.pdf", "empty.txt"}
    assert db.execute(select(AuditEvent).where(AuditEvent.action == "rfp.file_rejected")).first() is not None


def test_size_limit(as_admin: TestClient, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    rfp = create_rfp(as_admin, files=[("spec.pdf", PDF)])["rfp"]
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 10)
    res = _upload(as_admin, rfp["id"], [("big.pdf", PDF)])
    assert "larger than" in res["rejectedFiles"][0]["reason"]


def test_download_streams_attachment(as_admin: TestClient) -> None:
    rfp = create_rfp(as_admin, files=[("Spec – rev 1.pdf", PDF)])["rfp"]  # noqa: RUF001
    fid = rfp["files"][0]["id"]
    r = as_admin.get(f"/api/v1/rfps/{rfp['id']}/files/{fid}/download")
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["content-disposition"].startswith("attachment;")
    assert "Spec%20%E2%80%93%20rev%201.pdf" in r.headers["content-disposition"]
    assert r.headers["x-content-type-options"] == "nosniff"


def test_download_blocked_unless_scan_passed(as_admin: TestClient, db: Session) -> None:
    rfp = create_rfp(as_admin, files=[("spec.pdf", PDF)])["rfp"]
    fid = rfp["files"][0]["id"]
    db.execute(update(RfpFile).where(RfpFile.id == fid).values(scan_status="failed"))
    db.commit()
    r = as_admin.get(f"/api/v1/rfps/{rfp['id']}/files/{fid}/download")
    assert r.status_code == 409 and r.json()["code"] == "file_unavailable"


def test_file_permissions_and_cross_domain_isolation(app, as_admin: TestClient, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    des = create_rfp(as_admin, domain="DES", files=[("spec.pdf", PDF)])["rfp"]
    fid = des["files"][0]["id"]
    as_admin.put(f"/api/v1/rfps/{des['id']}/members", json={"userId": str(seeded.member.id), "role": "contributor"})
    with TestClient(app, headers={"X-Requested-With": "yrfp"}) as member:
        login(member, seeded.member.email)
        assert member.get(f"/api/v1/rfps/{des['id']}/files/{fid}/download").status_code == 200  # team can read
        assert _upload(member, des["id"], [("x.pdf", PDF)])["code"] == "not_rfp_manager"  # but not manage
    with TestClient(app, headers={"X-Requested-With": "yrfp"}) as manager:  # RSBM only
        login(manager, seeded.manager.email)
        assert manager.get(f"/api/v1/rfps/{des['id']}/files/{fid}/download").status_code == 404
        assert manager.patch(f"/api/v1/rfps/{des['id']}/files/{fid}", json={"note": "x"}).status_code == 404


def test_file_id_from_another_rfp_is_not_found(as_admin: TestClient) -> None:
    a = create_rfp(as_admin, files=[("a.pdf", PDF)])["rfp"]
    b = create_rfp(as_admin, files=[("b.pdf", PDF)])["rfp"]
    assert as_admin.get(f"/api/v1/rfps/{a['id']}/files/{b['files'][0]['id']}/download").status_code == 404


# ---------------------------------------------------------------- malware scanning (clamd protocol)


@pytest.fixture
def fake_clamd() -> Iterator[tuple[int, list[str]]]:
    """Minimal clamd INSTREAM server: replies FOUND when the stream contains the EICAR marker."""
    replies: list[str] = []
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()

    def serve() -> None:
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            with conn:
                data = b""
                while not data.endswith(struct.pack("!I", 0)):
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                infected = b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in data
                reply = "stream: Eicar-Test-Signature FOUND" if infected else "stream: OK"
                replies.append(reply)
                conn.sendall(reply.encode() + b"\0")

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    yield srv.getsockname()[1], replies
    srv.close()


def _clam_settings(port: int) -> Settings:
    return get_settings().model_copy(
        update={
            "virus_scan": "clamav",
            "clamav_host": "127.0.0.1",
            "clamav_port": port,
            "clamav_timeout_seconds": 5.0,
            "clamav_retry_seconds": 0.01,
        }
    )


def test_scanner_clean_and_infected(fake_clamd: tuple[int, list[str]]) -> None:
    port, _ = fake_clamd
    s = _clam_settings(port)
    assert scanner.scan(io.BytesIO(PDF), s) == ("clean", None)
    eicar = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    status, sig = scanner.scan(io.BytesIO(eicar), s)
    assert status == "infected" and sig == "Eicar-Test-Signature"


def test_scanner_unreachable_fails_closed() -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]  # nothing listens here after close
    assert scanner.scan(io.BytesIO(PDF), _clam_settings(port))[0] == "failed"


def test_scanner_retries_a_busy_scanner(fake_clamd: tuple[int, list[str]], monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A scanner that is briefly unavailable (signature reload, restart) is tried again before "failed"."""
    port, _ = fake_clamd
    calls: list[int] = []
    real = scanner._scan_once

    def flaky(stream, settings):  # type: ignore[no-untyped-def]
        calls.append(1)
        return ("failed", "ConnectionRefusedError") if len(calls) == 1 else real(stream, settings)

    monkeypatch.setattr(scanner, "_scan_once", flaky)
    assert scanner.scan(io.BytesIO(PDF), _clam_settings(port)) == ("clean", None) and len(calls) == 2


def test_failed_scan_is_retried_when_the_file_is_processed(
    as_admin: TestClient, fake_clamd, monkeypatch, db: Session
) -> None:  # type: ignore[no-untyped-def]
    """A file stored with "scan failed" is scanned again by processing ("Process again"), then read normally."""
    from yrfp.models import RfpFile

    port, replies = fake_clamd
    rfp = create_rfp(as_admin, files=[("spec.pdf", PDF)])["rfp"]
    f = db.get(RfpFile, rfp["files"][0]["id"])
    assert f is not None
    normal = f.parse_status  # what processing gives this file when the scan is clean
    f.scan_status, f.parse_status = "failed", "unsupported"
    db.commit()
    s = get_settings()
    for k, v in {"virus_scan": "clamav", "clamav_host": "127.0.0.1", "clamav_port": port}.items():
        monkeypatch.setattr(s, k, v)
    assert as_admin.post(f"/api/v1/rfps/{rfp['id']}/reprocess").status_code == 202
    db.expire_all()
    f = db.get(RfpFile, rfp["files"][0]["id"])
    assert f is not None and f.scan_status == "clean" and f.parse_status == normal and replies == ["stream: OK"]
    assert "scanner" not in (f.parse_error or "")


def test_infected_upload_rejected_through_api(as_admin: TestClient, fake_clamd, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    port, replies = fake_clamd
    s = get_settings()
    for k, v in {"virus_scan": "clamav", "clamav_host": "127.0.0.1", "clamav_port": port}.items():
        monkeypatch.setattr(s, k, v)
    rfp = create_rfp(as_admin, files=[("spec.pdf", PDF)])["rfp"]
    assert rfp["files"][0]["scanStatus"] == "clean"
    bad = PDF + b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE"
    res = _upload(as_admin, rfp["id"], [("infected.pdf", bad)])
    assert res["files"] == [] and "malware scanner" in res["rejectedFiles"][0]["reason"]
    assert len(replies) == 2


def test_production_requires_clamav() -> None:
    good = {
        "env": "prod",
        "secret_key": "x" * 40,
        "local_login_enabled": False,
        "cookie_secure": True,
        "oidc_issuer": "https://idp",
        "oidc_client_id": "c",
        "oidc_client_secret": "s",
        "allowed_origins": ["https://rfp.example"],
        "virus_scan": "clamav",
    }
    Settings(**good)
    with pytest.raises(ValueError, match="VIRUS_SCAN"):
        Settings(**{**good, "virus_scan": "off"})
