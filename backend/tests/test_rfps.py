"""Phase 2: RFP creation, visibility (domain + team), listing, editing, archive, status, outcome, team, home."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from tests.conftest import PASSWORD, Seeded, login
from tests.factories import EXE, PDF, create_rfp, docx
from yrfp.core.db import utcnow
from yrfp.files.storage import LocalStorage
from yrfp.models import AuditEvent, Rfp, RfpFile, RfpMember


def _as(app, email: str) -> TestClient:  # type: ignore[no-untyped-def]
    c = TestClient(app, headers={"X-Requested-With": "yrfp"})
    login(c, email)
    return c


# ---------------------------------------------------------------- create


def test_create_rfp_with_main_and_supporting_files(as_admin: TestClient, db: Session) -> None:
    res = create_rfp(
        as_admin,
        files=[("Tender spec.pdf", PDF), ("Appendix A.docx", docx())],
        customer="Fictional Port Authority",
        referenceNumber="FPA-T-001",
        tenderType="Tender",
        mainFileIndex=0,
    )
    rfp = res["rfp"]
    assert res["rejectedFiles"] == []
    assert rfp["status"] == "new" and rfp["domain"]["code"] == "DES" and rfp["owner"]["email"] == "admin@example.com"
    assert [(f["role"], f["filename"], f["fileType"]) for f in rfp["files"]] == [
        ("main", "Tender spec.pdf", "pdf"),
        ("tender_file", "Appendix A.docx", "docx"),
    ]
    assert rfp["files"][0]["includeInExtraction"] is True and rfp["files"][0]["scanStatus"] == "skipped"
    assert [m["role"] for m in rfp["members"]] == ["owner"]
    assert rfp["capabilities"]["canEdit"] is True and rfp["fileCount"] == 2
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "rfp.create")).scalar_one()
    assert ev.after["domain"] == "DES" and ev.after["files"] == ["Tender spec.pdf", "Appendix A.docx"]


def test_main_document_can_be_any_uploaded_file(as_admin: TestClient) -> None:
    rfp = create_rfp(as_admin, files=[("a.pdf", PDF), ("main.docx", docx())], mainFileIndex=1)["rfp"]
    assert {f["filename"]: f["role"] for f in rfp["files"]} == {"main.docx": "main", "a.pdf": "tender_file"}


def test_rfp_without_files_is_allowed(as_admin: TestClient) -> None:
    rfp = create_rfp(as_admin, brief="Brief-only enquiry from an affiliate.")["rfp"]
    assert rfp["files"] == [] and rfp["brief"].startswith("Brief-only")


def test_rejected_main_document_creates_nothing(as_admin: TestClient, db: Session, _storage: LocalStorage) -> None:
    res = create_rfp(as_admin, files=[("spec.pdf", EXE), ("ok.pdf", PDF)], expect=400)
    assert res["code"] == "main_file_rejected" and res["rejectedFiles"][0]["filename"] == "spec.pdf"
    assert db.execute(select(func.count(Rfp.id))).scalar_one() == 0
    assert not any(p.is_file() for p in _storage.root.rglob("*"))


def test_rejected_supporting_file_is_reported(as_admin: TestClient) -> None:
    res = create_rfp(as_admin, files=[("spec.pdf", PDF), ("tool.exe", EXE), ("macro.docx", docx(macro=True))])
    reasons = {r["filename"]: r["reason"] for r in res["rejectedFiles"]}
    assert "not allowed" in reasons["tool.exe"] and "Macro" in reasons["macro.docx"]
    assert [f["filename"] for f in res["rfp"]["files"]] == ["spec.pdf"]


def test_create_requires_permission(client: TestClient, seeded: Seeded) -> None:
    login(client, seeded.member.email)  # Team Member: no create_rfp
    assert create_rfp(client, expect=403)["code"] == "permission_denied"


def test_cannot_create_in_domain_without_membership(client: TestClient, seeded: Seeded) -> None:
    login(client, seeded.manager.email)  # RSBM only
    assert create_rfp(client, domain="DES", expect=400)["code"] == "domain_not_permitted"
    assert create_rfp(client, domain="NOPE", expect=400)["code"] == "domain_not_permitted"


def test_owner_must_belong_to_domain(as_admin: TestClient, seeded: Seeded) -> None:
    res = create_rfp(as_admin, domain="DES", ownerId=str(seeded.manager.id), expect=400)  # manager is RSBM only
    assert res["code"] == "user_not_in_domain"
    ok = create_rfp(as_admin, domain="RSBM", ownerId=str(seeded.manager.id))["rfp"]
    assert ok["owner"]["email"] == "manager@example.com"


def test_create_validation_errors(as_admin: TestClient) -> None:
    assert create_rfp(as_admin, title="   ", expect=422)["code"] == "validation_error"
    assert create_rfp(as_admin, tenderType="Bogus", expect=422)["code"] == "validation_error"
    assert create_rfp(as_admin, files=[("a.pdf", PDF)], mainFileIndex=3, expect=400)["code"] == "invalid_main_file"


# ---------------------------------------------------------------- visibility


def test_domain_and_team_visibility(app, as_admin: TestClient, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    des = create_rfp(as_admin, domain="DES")["rfp"]
    rsbm = create_rfp(as_admin, domain="RSBM", title="Fictional DCS Upgrade")["rfp"]

    manager = _as(app, seeded.manager.email)  # RSBM, view_all_rfps
    assert [r["id"] for r in manager.get("/api/v1/rfps").json()["items"]] == [rsbm["id"]]
    assert manager.get(f"/api/v1/rfps/{des['id']}").status_code == 404  # other domain: not found, not forbidden

    member = _as(app, seeded.member.email)  # DES, no view_all_rfps -> only RFPs on their team
    assert member.get("/api/v1/rfps").json()["total"] == 0
    assert member.get(f"/api/v1/rfps/{des['id']}").status_code == 404
    as_admin.put(f"/api/v1/rfps/{des['id']}/members", json={"userId": str(seeded.member.id), "role": "contributor"})
    assert [r["id"] for r in member.get("/api/v1/rfps").json()["items"]] == [des["id"]]
    detail = member.get(f"/api/v1/rfps/{des['id']}").json()
    assert detail["capabilities"]["canEdit"] is False  # contributor cannot manage the RFP
    assert member.patch(f"/api/v1/rfps/{des['id']}", json={"title": "x"}).json()["code"] == "not_rfp_manager"

    approver = _as(app, seeded.approver.email)  # no domains at all
    assert approver.get("/api/v1/rfps").json()["total"] == 0
    assert approver.get("/api/v1/home/counts").json()["total"] == 0


# ---------------------------------------------------------------- list


def test_list_search_filter_sort_paginate(as_admin: TestClient, db: Session) -> None:
    for i, (title, domain) in enumerate([("Alpha Blending", "DES"), ("Bravo TMS", "DES"), ("Charlie DCS", "RSBM")]):
        create_rfp(as_admin, title=title, domain=domain, customer=f"Customer {i}", referenceNumber=f"REF-{i}")
    q = lambda **p: as_admin.get("/api/v1/rfps", params=p).json()  # noqa: E731
    assert [r["title"] for r in q(sort="title")["items"]] == ["Alpha Blending", "Bravo TMS", "Charlie DCS"]
    assert q(sort="-title")["items"][0]["title"] == "Charlie DCS"
    assert q(q="bravo")["total"] == 1 and q(q="REF-2")["items"][0]["title"] == "Charlie DCS"
    assert q(domain="rsbm")["total"] == 1
    page = q(sort="title", pageSize=2, page=2)
    assert page["total"] == 3 and [r["title"] for r in page["items"]] == ["Charlie DCS"]
    db.execute(update(Rfp).where(Rfp.title == "Bravo TMS").values(status="in_progress"))
    db.commit()
    assert [r["title"] for r in q(status=["in_progress"])["items"]] == ["Bravo TMS"]
    assert as_admin.get("/api/v1/rfps", params={"sort": "drop table"}).json()["code"] == "invalid_sort"


def test_mine_filter(app, as_admin: TestClient, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    create_rfp(as_admin, domain="RSBM", title="Admin owned")
    create_rfp(as_admin, domain="RSBM", title="Manager owned", ownerId=str(seeded.manager.id))
    manager = _as(app, seeded.manager.email)
    assert [r["title"] for r in manager.get("/api/v1/rfps", params={"mine": True}).json()["items"]] == ["Manager owned"]
    assert manager.get("/api/v1/rfps").json()["total"] == 2


# ---------------------------------------------------------------- update / archive


def test_update_with_version_check_and_audit(as_admin: TestClient, db: Session) -> None:
    rfp = create_rfp(as_admin)["rfp"]
    due = (utcnow() + timedelta(days=10)).replace(microsecond=0).isoformat()
    r = as_admin.patch(
        f"/api/v1/rfps/{rfp['id']}", json={"customer": "New Customer", "dueAt": due}, headers={"If-Match": "1"}
    )
    assert r.status_code == 200 and r.json()["version"] == 2 and r.json()["customer"] == "New Customer"
    stale = as_admin.patch(f"/api/v1/rfps/{rfp['id']}", json={"customer": "Other"}, headers={"If-Match": "1"})
    assert stale.status_code == 412
    assert as_admin.patch(f"/api/v1/rfps/{rfp['id']}", json={"title": " "}).status_code in (400, 422)
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "rfp.update")).scalar_one()
    assert set(ev.after) == {"customer", "due_at"}


def test_change_owner_updates_team(as_admin: TestClient, seeded: Seeded, db: Session) -> None:
    rfp = create_rfp(as_admin, domain="RSBM")["rfp"]
    r = as_admin.patch(f"/api/v1/rfps/{rfp['id']}", json={"ownerId": str(seeded.manager.id)})
    assert r.json()["owner"]["email"] == "manager@example.com"
    roles = dict(db.execute(select(RfpMember.user_id, RfpMember.role).where(RfpMember.rfp_id == rfp["id"])).all())
    assert roles == {seeded.manager.id: "owner"}
    bad = as_admin.patch(f"/api/v1/rfps/{rfp['id']}", json={"ownerId": str(seeded.member.id)})  # member is DES
    assert bad.json()["code"] == "user_not_in_domain"


def test_archive_and_restore(as_admin: TestClient) -> None:
    rfp = create_rfp(as_admin)["rfp"]
    archived = as_admin.post(f"/api/v1/rfps/{rfp['id']}/archive").json()
    assert archived["archivedAt"] and archived["capabilities"]["canEdit"] is False
    assert as_admin.get("/api/v1/rfps").json()["total"] == 0
    assert as_admin.get("/api/v1/rfps", params={"archived": True}).json()["total"] == 1
    assert as_admin.get("/api/v1/home/counts").json()["total"] == 0
    assert as_admin.patch(f"/api/v1/rfps/{rfp['id']}", json={"customer": "x"}).json()["code"] == "rfp_archived"
    assert as_admin.post(f"/api/v1/rfps/{rfp['id']}/restore").json()["archivedAt"] is None
    assert as_admin.get("/api/v1/rfps").json()["total"] == 1


# ---------------------------------------------------------------- status and outcome


def test_status_machine_and_outcome(as_admin: TestClient, db: Session) -> None:
    rfp = create_rfp(as_admin)["rfp"]
    url = f"/api/v1/rfps/{rfp['id']}"
    assert as_admin.post(f"{url}/transition", json={"to": "extracting"}).json()["code"] == "system_transition"
    assert as_admin.post(f"{url}/transition", json={"to": "submitted"}).json()["code"] == "invalid_transition"
    assert as_admin.patch(f"{url}/outcome", json={"outcome": "won"}).json()["code"] == "not_submitted"

    db.execute(update(Rfp).where(Rfp.id == rfp["id"]).values(status="approved"))  # reached via review (Phase 7)
    db.commit()
    assert as_admin.get(url).json()["capabilities"]["canTransition"] == ["submitted"]
    sub = as_admin.post(f"{url}/transition", json={"to": "submitted"}).json()
    assert sub["status"] == "submitted" and sub["submittedAt"] and sub["capabilities"]["canRecordOutcome"]
    out = as_admin.patch(f"{url}/outcome", json={"outcome": "lost", "reason": "Price"}).json()
    assert out["outcome"] == "lost" and out["outcomeReason"] == "Price"
    assert as_admin.patch(f"{url}/outcome", json={"outcome": "maybe"}).status_code == 422


# ---------------------------------------------------------------- team


def test_team_management_rules(as_admin: TestClient, seeded: Seeded) -> None:
    rfp = create_rfp(as_admin, domain="DES")["rfp"]
    url = f"/api/v1/rfps/{rfp['id']}/members"
    r = as_admin.put(url, json={"userId": str(seeded.member.id), "role": "reviewer"})
    assert {m["user"]["email"]: m["role"] for m in r.json()["members"]} == {
        "admin@example.com": "owner",
        "member@example.com": "reviewer",
    }
    assert (
        as_admin.put(url, json={"userId": str(seeded.manager.id), "role": "reviewer"}).json()["code"]
        == "user_not_in_domain"
    )
    assert (
        as_admin.put(url, json={"userId": str(seeded.admin.id), "role": "reviewer"}).json()["code"] == "already_owner"
    )
    assert as_admin.put(url, json={"userId": str(seeded.member.id), "role": "owner"}).status_code == 422
    assert as_admin.delete(f"{url}/{seeded.admin.id}").json()["code"] == "owner_required"
    assert len(as_admin.delete(f"{url}/{seeded.member.id}").json()["members"]) == 1


def test_assignable_users_limited_to_domain(as_admin: TestClient) -> None:
    emails = [u["email"] for u in as_admin.get("/api/v1/rfps/assignable-users", params={"domain": "RSBM"}).json()]
    assert emails == ["admin@example.com", "manager@example.com"]


# ---------------------------------------------------------------- home


def test_home_counts_and_activity(as_admin: TestClient, db: Session) -> None:
    now = utcnow()
    specs = [
        ("A", "new", 2),
        ("B", "in_progress", 3),
        ("C", "approved", 30),
        ("D", "submitted", 1),
        ("E", "drafting", -2),
    ]
    for title, status, days in specs:
        rid = create_rfp(as_admin, title=title, dueAt=(now + timedelta(days=days)).isoformat())["rfp"]["id"]
        db.execute(update(Rfp).where(Rfp.id == rid).values(status=status))
    db.commit()
    c = as_admin.get("/api/v1/home/counts").json()
    assert c == {
        "total": 5,
        "new": 1,
        "inProgress": 2,
        "readyToExport": 1,
        "submitted": 1,
        "dueThisWeek": 2,
        "overdue": 1,
    }
    assert as_admin.get("/api/v1/home/counts", params={"domain": "RSBM"}).json()["total"] == 0
    activity = as_admin.get("/api/v1/home/activity", params={"limit": 3}).json()
    assert len(activity) == 3


def test_login_password_unchanged_constant() -> None:
    assert len(PASSWORD) >= 12  # guards the shared fixture credential
    assert db_models_have_no_cross_domain_shortcut()


def db_models_have_no_cross_domain_shortcut() -> bool:
    # RfpFile has no domain column of its own: its domain always comes from the parent RFP (single source).
    return not hasattr(RfpFile, "business_domain_id")
