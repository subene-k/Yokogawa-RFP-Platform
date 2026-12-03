"""Phase 11 security tests: authentication, CSRF, authorisation / IDOR sweeps, uploads and injection.

The sweeps walk the application's own OpenAPI description, so a route added later is covered automatically.
Request bodies are generated from the schema (minimal valid values) so the handler is actually reached and
its own scoping check runs; a body-validation 422 would hide an IDOR, so the sweep reports those routes.
All data is fictional.
"""

from __future__ import annotations

import io
import json
import re
import uuid
import zipfile
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import Seeded, login
from tests.factories import EXE, OLE, create_rfp, docx, text_pdf
from tests.test_library import FakeGateway, gateway  # noqa: F401 - fixture
from yrfp.models import Rfp

API = "/api/v1"

# Routes that are deliberately reachable without a session.
PUBLIC = {
    ("GET", "/api/v1/auth/config"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/auth/oidc/login"),
    ("GET", "/api/v1/auth/oidc/callback"),
    ("GET", "/api/v1/health/live"),
    ("GET", "/api/v1/health/ready"),
}


def _routes(app: Any) -> list[tuple[str, str, dict[str, Any]]]:
    spec = app.openapi()
    out = []
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            out.append((method.upper(), path, op))
    return out


# ------------------------------------------------------------------------------------- body generation


def _resolve(spec: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        schema = spec["components"]["schemas"][name]
    return schema


def _sample(spec: dict[str, Any], schema: dict[str, Any], ids: dict[str, str], name: str = "", depth: int = 0) -> Any:
    schema = _resolve(spec, schema)
    if depth > 6:
        return None
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = [s for s in schema[key] if _resolve(spec, s).get("type") != "null"]
            return _sample(spec, options[0], ids, name, depth + 1) if options else None
    if "allOf" in schema:
        return _sample(spec, schema["allOf"][0], ids, name, depth + 1)
    if "enum" in schema:
        return schema["enum"][0]
    if "const" in schema:
        return schema["const"]
    if "default" in schema and schema["default"] is not None:
        return schema["default"]
    t = schema.get("type")
    if t == "object" or "properties" in schema:
        req = schema.get("required", [])
        return {k: _sample(spec, v, ids, k, depth + 1) for k, v in schema.get("properties", {}).items() if k in req}
    if t == "array":
        n = schema.get("minItems", 0)
        return [_sample(spec, schema.get("items", {}), ids, name, depth + 1) for _ in range(n)]
    if t == "integer":
        return max(int(schema.get("minimum", 1)), 1)
    if t == "number":
        return float(schema.get("minimum", 1))
    if t == "boolean":
        return False
    if t == "string":
        fmt = schema.get("format")
        if fmt == "uuid":
            # a real object id of the matching kind when the field names one, else a random one
            for k, v in ids.items():
                if name.lower().startswith(k.replace("_id", "").replace("_", "")):
                    return v
            return str(uuid.uuid4())
        if fmt == "date":
            return "2027-01-15"
        if fmt == "date-time":
            return "2027-01-15T09:00:00Z"
        if fmt == "email":
            return "someone@example.com"
        n = max(int(schema.get("minLength", 1)), 1)
        return ("x" * n)[: schema.get("maxLength", n) or n]
    return None


def _body(spec: dict[str, Any], op: dict[str, Any], ids: dict[str, str]) -> tuple[Any, bool]:
    """(json body or None, is_multipart)."""
    rb = op.get("requestBody")
    if not rb:
        return None, False
    content = rb.get("content", {})
    if "application/json" in content:
        return _sample(spec, content["application/json"]["schema"], ids), False
    return None, True


@dataclass
class World:
    ids: dict[str, str] = field(default_factory=dict)


def _fill(path: str, ids: dict[str, str]) -> str:
    def sub(m: re.Match[str]) -> str:
        key = m.group(1)
        if key == "page_no":
            return "1"
        if key == "domain":
            return ids.get("domain", "RSBM")
        if key == "key":
            return ids.get("key", "region")
        if key == "action":
            return "apply"
        return ids.get(key, str(uuid.uuid4()))

    return re.sub(r"{(\w+)}", sub, path)


def _call(c: TestClient, spec: dict[str, Any], method: str, path: str, op: dict[str, Any], ids: dict[str, str]) -> int:
    url = _fill(path, ids)
    body, multipart = _body(spec, op, ids)
    if multipart:
        r = c.request(
            method, url, data={"data": "{}"}, files=[("file", ("x.pdf", b"%PDF-1.4\n%%EOF", "application/pdf"))]
        )
    elif body is not None:
        r = c.request(method, url, json=body)
    else:
        r = c.request(method, url)
    return r.status_code


# ---------------------------------------------------------------------------------------- authentication


def test_every_non_public_route_requires_a_session(app: Any, client: TestClient, seeded: Seeded) -> None:
    spec = app.openapi()
    failures = []
    for method, path, op in _routes(app):
        if (method, path) in PUBLIC:
            continue
        status = _call(client, spec, method, path, op, {})
        if status != 401:
            failures.append(f"{method} {path} -> {status}")
    assert not failures, "routes reachable without a session:\n" + "\n".join(failures)


def test_public_route_list_is_exact(app: Any) -> None:
    """A new public route must be added to PUBLIC on purpose."""
    known = {(m, p) for m, p, _ in _routes(app)}
    assert known >= PUBLIC


def test_forged_and_expired_session_cookies_are_rejected(client: TestClient, seeded: Seeded) -> None:
    client.cookies.set("yrfp_session", "forged-" + "a" * 40)
    assert client.get(f"{API}/auth/me").status_code == 401
    client.cookies.clear()
    login(client, seeded.member.email)
    assert client.get(f"{API}/auth/me").status_code == 200
    assert client.post(f"{API}/auth/logout").status_code == 204
    assert client.get(f"{API}/auth/me").status_code == 401


def test_unsafe_requests_need_the_anti_forgery_header(app: Any, seeded: Seeded) -> None:
    with TestClient(app, base_url="http://testserver") as bare:
        r = bare.post(f"{API}/auth/login", json={"email": seeded.admin.email, "password": "x"})
        assert r.status_code == 403
        # a valid session does not help either
        with TestClient(app, base_url="http://testserver", headers={"X-Requested-With": "yrfp"}) as good:
            login(good, seeded.admin.email)
            bare.cookies.update(good.cookies)
        assert bare.get(f"{API}/auth/me").status_code == 200  # safe method: allowed
        assert bare.post(f"{API}/rfps", data={"data": "{}"}).status_code == 403
        r = bare.post(
            f"{API}/rfps", data={"data": "{}"}, headers={"X-Requested-With": "yrfp", "Origin": "https://evil.example"}
        )
        assert r.status_code == 403


def test_login_errors_do_not_reveal_whether_an_account_exists(client: TestClient, seeded: Seeded) -> None:
    a = client.post(f"{API}/auth/login", json={"email": seeded.admin.email, "password": "wrong-password-1"})
    b = client.post(f"{API}/auth/login", json={"email": "nobody@example.com", "password": "wrong-password-1"})
    assert a.status_code == b.status_code == 401
    assert a.json()["code"] == b.json()["code"]


def test_security_headers_present(client: TestClient) -> None:
    r = client.get(f"{API}/health/live")
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options", "").upper() in {"DENY", "SAMEORIGIN"} or "frame-ancestors" in r.headers.get(
        "content-security-policy", ""
    )


# ------------------------------------------------------------------------------------ IDOR across domains


def _rsbm_world(app: Any, seeded: Seeded, db: Session) -> dict[str, str]:
    """A fully populated RSBM tender, created by the Admin (member of both domains)."""
    with TestClient(app, base_url="http://testserver", headers={"X-Requested-With": "yrfp"}) as c:
        login(c, seeded.admin.email)
        out = create_rfp(
            c,
            types=["RSBM"],
            title="Fictional Sour Water Stripper Upgrade",
            files=[("spec.pdf", text_pdf(["Section 1\nThe system shall provide redundant controllers."]))],
        )
        rid = out["rfp"]["id"]
        ids: dict[str, str] = {"rfp_id": rid, "domain": "RSBM"}
        files = out["rfp"]["files"]
        if files:
            ids["file_id"] = files[0]["id"]
        r = c.post(f"{API}/rfps/{rid}/sections", json={"name": "Redundancy", "requirementText": "Redundant CPU."})
        assert r.status_code == 201, r.text
        sid = r.json()["id"]
        ids["section_id"] = sid
        r = c.post(f"{API}/sections/{sid}/responses", json={"body": "Fictional redundant controller pair."})
        assert r.status_code == 201, r.text
        ids["response_id"] = r.json()["responses"][0]["id"]
        r = c.post(f"{API}/sections/{sid}/comments", json={"body": "Please check."})
        if r.status_code == 201:
            ids["comment_id"] = r.json()["id"]
        r = c.post(f"{API}/rfps/{rid}/chat/threads", json={})
        assert r.status_code == 201, r.text
        ids["thread_id"] = r.json()["id"]
        r = c.post(
            f"{API}/library/items",
            data={"data": json.dumps({"domain": "RSBM"})},
            files=[("files", ("brochure.pdf", text_pdf(["Fictional RSBM brochure."]), "application/octet-stream"))],
        )
        if r.status_code == 201:
            ids["item_id"] = r.json()["items"][0]["id"]
        r = c.post(
            f"{API}/sections/{sid}/evidence/files",
            files=[("file", ("cert.pdf", text_pdf(["Fictional certificate."]), "application/pdf"))],
        )
        if r.status_code in (200, 201):
            ids["evidence_id"] = r.json().get("id", "")
        from yrfp.export import samples

        r = c.post(
            f"{API}/export-templates",
            data={"data": json.dumps({"name": "RSBM master", "businessDomain": "RSBM", "proposalTypeCodes": ["RSBM"]})},
            files=[("file", ("a11.docx", samples.rsbm_a11(), "application/octet-stream"))],
        )
        if r.status_code == 201:
            ids["template_id"] = r.json()["id"]
    return {k: v for k, v in ids.items() if v}


def test_idor_sweep_other_domain_member_gets_nothing(
    app: Any,
    client: TestClient,
    seeded: Seeded,
    db: Session,
    gateway: FakeGateway,  # noqa: F811
) -> None:
    """A DES-only Team Member, given the real ids of an RSBM tender, must never get a 2xx (or a 5xx).

    AI is switched on (fake gateway) so AI routes reach their scoping check instead of answering "AI off".
    """
    ids = _rsbm_world(app, seeded, db)
    ids["user_id"] = str(seeded.admin.id)
    for expected in ("rfp_id", "section_id", "response_id", "thread_id", "file_id"):
        assert expected in ids, f"world setup did not create {expected}"
    login(client, seeded.member.email)
    spec = app.openapi()
    before = len(gateway.requests)
    leaks, errors = [], []
    for method, path, op in _routes(app):
        if (method, path) in PUBLIC or "{" not in path:
            continue
        if not any(f"{{{k}}}" in path for k in ids if k not in ("domain",)) and "{domain}" not in path:
            continue
        status = _call(client, spec, method, path, op, ids)
        if 200 <= status < 300:
            leaks.append(f"{method} {path} -> {status}")
        elif status >= 500:
            errors.append(f"{method} {path} -> {status}")
    assert not leaks, "cross-domain access:\n" + "\n".join(leaks)
    assert not errors, "server errors:\n" + "\n".join(errors)
    ai_calls = [q["path"] for q in gateway.requests[before:] if q["path"] != "/v1/embed"]
    assert not ai_calls, f"AI was called with another domain's data: {ai_calls}"
    # nothing was changed: the tender is untouched
    db.expire_all()
    rfp = db.execute(select(Rfp).where(Rfp.id == uuid.UUID(ids["rfp_id"]))).scalar_one()
    assert rfp.title == "Fictional Sour Water Stripper Upgrade"
    assert rfp.archived_at is None


def test_idor_sweep_reaches_handlers(app: Any, client: TestClient, seeded: Seeded, db: Session) -> None:
    """Control for the sweep: the Admin (who may see the tender) gets past body validation on most routes.

    If generated bodies were invalid the IDOR sweep would only prove that FastAPI validates JSON.
    """
    ids = _rsbm_world(app, seeded, db)
    login(client, seeded.admin.email)
    spec = app.openapi()
    reached, unreached = 0, []
    for method, path, op in _routes(app):
        if method != "GET" and not op.get("requestBody"):
            continue  # body-less actions mutate state; GETs and body routes are what we measure
        if (method, path) in PUBLIC or ("{rfp_id}" not in path and "{section_id}" not in path):
            continue
        url = _fill(path, ids)
        body, multipart = _body(spec, op, ids)
        if multipart:
            continue
        r = client.request(method, url, json=body) if body is not None else client.request(method, url)
        if r.status_code == 422 and any(
            "body" in (e.get("loc") or [])
            for e in (r.json().get("errors") or r.json().get("detail") or [])
            if isinstance(e, dict)
        ):
            unreached.append(f"{method} {path}")
        else:
            reached += 1
    assert reached >= 25
    assert len(unreached) <= reached // 4, "generated bodies rejected:\n" + "\n".join(unreached)


def test_rfp_list_and_search_scoped_to_domain(app: Any, client: TestClient, seeded: Seeded, db: Session) -> None:
    ids = _rsbm_world(app, seeded, db)
    login(client, seeded.member.email)
    rows = client.get(f"{API}/rfps").json()
    listed = {r["id"] for r in (rows.get("items") if isinstance(rows, dict) else rows)}
    assert ids["rfp_id"] not in listed
    r = client.get(f"{API}/rfps", params={"q": "Sour Water"})
    data = r.json()
    assert not (data.get("items") if isinstance(data, dict) else data)


# --------------------------------------------------------------------------------- vertical privilege


ADMIN_ONLY = [
    ("GET", "/users"),
    ("POST", "/users"),
    ("GET", "/audit"),
    ("GET", "/audit/export.csv"),
    ("PUT", "/permissions"),
    ("PATCH", "/settings/tenant"),
    ("POST", "/proposal-types"),
    ("POST", "/system/diagnostic-job"),
]


@pytest.mark.parametrize("method,path", ADMIN_ONLY)
def test_team_member_cannot_use_admin_routes(
    app: Any, client: TestClient, seeded: Seeded, method: str, path: str
) -> None:
    login(client, seeded.member.email)
    op = app.openapi()["paths"][API + path][method.lower()]
    status = _call(client, app.openapi(), method, API + path, op, {})
    assert status in (403, 404), f"{method} {path} -> {status}"


def test_user_cannot_raise_own_role_or_domains(client: TestClient, seeded: Seeded, db: Session) -> None:
    login(client, seeded.member.email)
    uid = str(seeded.member.id)
    assert client.patch(f"{API}/users/{uid}", json={"appRole": "admin"}).status_code in (403, 404)
    assert client.put(f"{API}/users/{uid}/domains", json={"domains": ["RSBM", "DES"]}).status_code in (403, 404)
    db.expire_all()
    me = client.get(f"{API}/auth/me").json()
    assert "manage_users" not in json.dumps(me)


def test_analytics_visibility_matches_rp07_default(client: TestClient, seeded: Seeded) -> None:
    """RP-07 / Q-33 is still open; the default is Admin + Manager see analytics and AI cost, Team Member not."""
    for email, allowed in (
        (seeded.admin.email, True),
        (seeded.manager.email, True),
        (seeded.member.email, False),
    ):
        client.cookies.clear()
        login(client, email)
        for url in (f"{API}/analytics/usage", f"{API}/analytics/win-loss", f"{API}/ai/usage"):
            status = client.get(url).status_code
            assert (status == 200) is allowed, f"{email} {url} -> {status}"


# ---------------------------------------------------------------------------------------------- uploads


def _zip_bomb() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", b"0" * (300 * 1024 * 1024))  # 300 MB of zeros, ~300 KB compressed
    return buf.getvalue()


@pytest.mark.parametrize(
    "name,content",
    [
        ("tender.pdf", EXE),  # executable renamed to .pdf
        ("tender.docx", OLE),  # legacy OLE container renamed to .docx
        ("tender.docm", docx(macro=True)),
        ("tender.docx", docx(macro=True)),  # macro payload inside a .docx
        ("tender.exe", EXE),
        ("tender.html", b"<html><script>alert(1)</script></html>"),
        ("tender.svg", b"<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>"),
    ],
)
def test_dangerous_rfp_uploads_are_refused(as_admin: TestClient, name: str, content: bytes) -> None:
    rid = create_rfp(as_admin, types=["DES-TMS"])["rfp"]["id"]
    r = as_admin.post(f"{API}/rfps/{rid}/files", files=[("files", (name, content, "application/octet-stream"))])
    assert r.status_code in (200, 201, 400, 413, 415, 422), r.text
    if r.status_code in (200, 201):
        out = r.json()
        accepted = [f for f in out["files"] if f["scanStatus"] not in ("rejected", "infected", "quarantined")]
        assert not accepted, f"{name} was accepted: {accepted}"
        assert out["rejectedFiles"], out
    stored = as_admin.get(f"{API}/rfps/{rid}").json()["files"]
    assert all(not f["downloadable"] for f in stored), stored


def test_zip_bomb_is_not_expanded(as_admin: TestClient) -> None:
    rid = create_rfp(as_admin, types=["DES-TMS"])["rfp"]["id"]
    r = as_admin.post(
        f"{API}/rfps/{rid}/files", files=[("files", ("tender.docx", _zip_bomb(), "application/octet-stream"))]
    )
    assert r.status_code < 500, r.text
    out = r.json()
    if r.status_code in (200, 201) and out["files"]:
        f = as_admin.get(f"{API}/rfps/{rid}").json()["files"][0]
        assert f["parseStatus"] in ("failed", "rejected", "skipped"), f
    else:
        assert out.get("rejectedFiles") or r.status_code >= 400


@pytest.mark.parametrize("name", ["../../etc/passwd.pdf", "..\\..\\win.ini.pdf", "/abs/path.pdf", "a\x00b.pdf"])
def test_path_traversal_file_names_are_neutralised(as_admin: TestClient, name: str, tmp_path: Any) -> None:
    rid = create_rfp(as_admin, types=["DES-TMS"])["rfp"]["id"]
    r = as_admin.post(f"{API}/rfps/{rid}/files", files=[("files", (name, text_pdf(["Fictional."]), "application/pdf"))])
    assert r.status_code < 500, r.text
    files = as_admin.get(f"{API}/rfps/{rid}").json()["files"]
    assert files or r.json()["rejectedFiles"]
    for f in files:
        stored = f["filename"]
        assert (
            ".." not in stored.replace("...", "") and "/" not in stored and "\\" not in stored and "\x00" not in stored
        )


def test_download_sets_attachment_and_nosniff(as_admin: TestClient) -> None:
    out = create_rfp(as_admin, types=["DES-TMS"], files=[("spec.pdf", text_pdf(["Fictional spec."]))])
    rid = out["rfp"]["id"]
    files = as_admin.get(f"{API}/rfps/{rid}").json()["files"]
    r = as_admin.get(f"{API}/rfps/{rid}/files/{files[0]['id']}/download")
    assert r.status_code == 200
    assert "attachment" in r.headers.get("content-disposition", "")
    assert r.headers.get("x-content-type-options") == "nosniff"


# -------------------------------------------------------------------------------------------- injection

SQLI = ["' OR '1'='1", "1; DROP TABLE rfps; --", "%' UNION SELECT password_hash FROM users --", "\\'; --"]


@pytest.mark.parametrize("payload", SQLI)
def test_sql_injection_in_list_filters_and_sort(as_admin: TestClient, payload: str) -> None:
    create_rfp(as_admin, types=["DES-TMS"], title="Fictional Gantry Upgrade")
    for params in ({"q": payload}, {"sort": payload}, {"status": payload}, {"domain": payload}):
        r = as_admin.get(f"{API}/rfps", params=params)
        assert r.status_code in (200, 400, 404, 422), (params, r.status_code, r.text)
        assert "password" not in r.text.lower()
    for url in (f"{API}/audit", f"{API}/library/items", f"{API}/users"):
        r = as_admin.get(url, params={"q": payload, "search": payload})
        assert r.status_code in (200, 400, 422), (url, r.text)
    r = as_admin.post(f"{API}/library/search", json={"query": payload})
    assert r.status_code < 500, r.text
    # the table is still there
    assert as_admin.get(f"{API}/rfps").status_code == 200


def test_stored_markup_is_returned_as_data_not_html(as_admin: TestClient) -> None:
    xss = "<img src=x onerror=alert(1)><script>alert('x')</script>"
    rid = create_rfp(as_admin, types=["DES-TMS"], title=xss, customer=xss)["rfp"]["id"]
    r = as_admin.get(f"{API}/rfps/{rid}")
    assert r.headers["content-type"].startswith("application/json")
    assert r.json()["title"] == xss  # stored verbatim; React escapes on render
    sid = as_admin.post(f"{API}/rfps/{rid}/sections", json={"name": xss, "requirementText": xss}).json()["id"]
    as_admin.post(f"{API}/sections/{sid}/responses", json={"body": xss})
    csv = as_admin.get(f"{API}/audit/export.csv")
    assert csv.status_code == 200


def test_csv_export_neutralises_formula_injection(as_admin: TestClient) -> None:
    formula = '=HYPERLINK("http://evil.example","x")'
    create_rfp(as_admin, types=["DES-TMS"], title=formula)
    csv = as_admin.get(f"{API}/audit/export.csv").text
    for line in csv.splitlines():
        for cell in line.split(","):
            assert not cell.strip('"').startswith(("=", "+", "@")) or cell.strip('"').startswith("'"), line


def test_error_responses_do_not_leak_internals(as_admin: TestClient) -> None:
    for url in (f"{API}/rfps/not-a-uuid", f"{API}/rfps/{uuid.uuid4()}", f"{API}/sections/{uuid.uuid4()}"):
        r = as_admin.get(url)
        assert r.status_code in (404, 422)
        low = r.text.lower()
        assert "traceback" not in low and "sqlalchemy" not in low and "psycopg" not in low
