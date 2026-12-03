"""Phase 11 data isolation between the RSBM and DES business domains (fictional data only).

A marker word is written into every kind of RSBM record (tender title, customer, requirement, answer, comment,
library document, export template). Every GET route without path parameters and the search routes are then
read by DES-only users of each role; the marker must never appear. SHARED library content is the one
documented exception (D-034) and is checked separately.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.conftest import Seeded, _make_user, login
from tests.factories import create_rfp, text_pdf
from tests.test_library import FakeGateway, gateway  # noqa: F401 - fixture
from yrfp.export import samples

API = "/api/v1"
MARK = "Quokkastrand"  # fictional word that appears only in RSBM records
DES_MARK = "Wombatgrove"  # and one only in DES records


def _populate(c: TestClient, domain: str, mark: str, types: list[str]) -> dict[str, str]:
    out = create_rfp(
        c,
        types=types,
        title=f"{mark} fictional tender",
        customer=f"{mark} Refining Co",
        files=[(f"{mark}.pdf", text_pdf([f"{mark} specification. The {mark} unit shall be redundant."]))],
    )
    rid = out["rfp"]["id"]
    sid = c.post(
        f"{API}/rfps/{rid}/sections", json={"name": f"{mark} redundancy", "requirementText": f"{mark} redundant CPU"}
    ).json()["id"]
    assert c.post(f"{API}/sections/{sid}/responses", json={"body": f"{mark} answer"}).status_code == 201
    c.post(f"{API}/sections/{sid}/comments", json={"body": f"{mark} comment"})
    lib = c.post(
        f"{API}/library/items",
        data={"data": json.dumps({"domain": domain, "approve": True})},
        files=[("files", (f"{mark} brochure.pdf", text_pdf([f"{mark} brochure text."]), "application/pdf"))],
    )
    assert lib.status_code == 201, lib.text
    tpl = c.post(
        f"{API}/export-templates",
        data={"data": json.dumps({"name": f"{mark} master", "businessDomain": domain, "proposalTypeCodes": types})},
        files=[("file", ("master.docx", samples.rsbm_a11(), "application/octet-stream"))],
    )
    assert tpl.status_code == 201, tpl.text
    # an outcome so the analytics have something to count
    return {"rfp_id": rid, "section_id": sid, "item_id": lib.json()["items"][0]["id"]}


@pytest.fixture
def two_domains(app: Any, seeded: Seeded, db: Session, gateway: FakeGateway) -> dict[str, Any]:  # noqa: F811
    with TestClient(app, base_url="http://testserver", headers={"X-Requested-With": "yrfp"}) as c:
        login(c, seeded.admin.email)
        rsbm = _populate(c, "RSBM", MARK, ["RSBM"])
        des = _populate(c, "DES", DES_MARK, ["DES-TMS"])
    des_manager = _make_user(db, seeded.tenant_id, "des.manager@example.com", "Dee Manager", "manager", [seeded.des_id])
    des_approver = _make_user(
        db, seeded.tenant_id, "des.approver@example.com", "Dan Approver", "approver", [seeded.des_id]
    )
    db.commit()
    return {"rsbm": rsbm, "des": des, "des_users": [seeded.member.email, des_manager.email, des_approver.email]}


def _list_routes(app: Any) -> list[str]:
    spec = app.openapi()
    skip = {"/api/v1/auth/oidc/login", "/api/v1/auth/oidc/callback", "/api/v1/health/live", "/api/v1/health/ready"}
    return [p for p, m in spec["paths"].items() if "get" in m and "{" not in p and p not in skip]


def test_des_users_never_see_rsbm_records(app: Any, client: TestClient, two_domains: dict[str, Any]) -> None:
    routes = _list_routes(app)
    assert len(routes) >= 25
    seen_own = False
    for email in two_domains["des_users"]:
        client.cookies.clear()
        login(client, email)
        for url in routes:
            r = client.get(url)
            assert r.status_code < 500, (email, url, r.text)
            assert MARK not in r.text, f"{email} saw RSBM data in GET {url}"
            seen_own = seen_own or DES_MARK in r.text
        # search and filter routes
        for url, body in (
            (f"{API}/library/search", {"query": f"{MARK} brochure"}),
            (f"{API}/library/search", {"query": "brochure text", "domain": "RSBM"}),
        ):
            r = client.post(url, json=body)
            assert r.status_code < 500 and MARK not in r.text, (email, url, r.text)
        for params in ({"q": MARK}, {"domain": "RSBM"}, {"businessDomain": "RSBM"}):
            r = client.get(f"{API}/rfps", params=params)
            assert MARK not in r.text, (email, params)
        r = client.get(f"{API}/analytics/usage", params={"domain": "RSBM"})
        assert r.status_code in (403, 404), (email, r.status_code)
    assert seen_own, "positive control: DES users should see DES records somewhere"


def test_rsbm_manager_never_sees_des_records(
    app: Any, client: TestClient, seeded: Seeded, two_domains: dict[str, Any]
) -> None:
    login(client, seeded.manager.email)  # RSBM only
    for url in _list_routes(app):
        r = client.get(url)
        assert r.status_code < 500, (url, r.text)
        assert DES_MARK not in r.text, f"RSBM manager saw DES data in GET {url}"
    r = client.post(f"{API}/library/search", json={"query": f"{DES_MARK} brochure text"})
    assert DES_MARK not in r.text


def test_shared_library_item_is_the_only_crossing(
    client: TestClient, as_admin: TestClient, seeded: Seeded, two_domains: dict[str, Any]
) -> None:
    item = two_domains["rsbm"]["item_id"]
    r = as_admin.post(f"{API}/library/items/{item}/share", json={"shared": True, "reason": "Corporate brochure"})
    assert r.status_code == 200, r.text
    as_admin.cookies.clear()
    login(client, seeded.member.email)
    assert client.get(f"{API}/library/items/{item}").status_code == 200
    # the rest of RSBM stays hidden
    rid = two_domains["rsbm"]["rfp_id"]
    assert client.get(f"{API}/rfps/{rid}").status_code == 404
    assert client.get(f"{API}/sections/{two_domains['rsbm']['section_id']}").status_code == 404


def test_ai_usage_and_audit_are_domain_or_admin_scoped(
    client: TestClient, seeded: Seeded, two_domains: dict[str, Any]
) -> None:
    """The audit log is Admin-only; AI usage lists no tender titles of other domains."""
    login(client, seeded.member.email)
    assert client.get(f"{API}/audit").status_code == 403
    client.cookies.clear()
    login(client, seeded.manager.email)
    r = client.get(f"{API}/ai/usage")
    assert r.status_code == 200 and DES_MARK not in r.text
