from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import PASSWORD, Seeded, login
from yrfp.models import AuditEvent


def _create(c: TestClient, **kw: object) -> dict:  # type: ignore[type-arg]
    body = {
        "email": "new.user@example.com",
        "displayName": "New User",
        "role": "team_member",
        "domainCodes": ["DES"],
        **kw,
    }
    r = c.post("/api/v1/users", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_list_users_paginated_and_searchable(as_admin: TestClient) -> None:
    page = as_admin.get("/api/v1/users", params={"pageSize": 2}).json()
    assert page["total"] == 4 and len(page["items"]) == 2 and page["pageSize"] == 2
    found = as_admin.get("/api/v1/users", params={"q": "MANAGER"}).json()
    assert [u["email"] for u in found["items"]] == ["manager@example.com"]
    assert found["items"][0]["domains"][0]["code"] == "RSBM"


def test_create_user_with_domains_and_audit(as_admin: TestClient, db: Session) -> None:
    u = _create(as_admin, domainCodes=["des", "RSBM"])
    assert u["role"] == "team_member" and u["roleLabel"] == "Team Member"
    assert sorted(d["code"] for d in u["domains"]) == ["DES", "RSBM"]
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "user.create")).scalar_one()
    assert ev.after["domains"] == ["DES", "RSBM"] and "password" not in (ev.after or {})


def test_duplicate_email_case_insensitive(as_admin: TestClient) -> None:
    r = as_admin.post("/api/v1/users", json={"email": "ADMIN@example.com", "displayName": "Dup", "role": "admin"})
    assert r.status_code == 409 and r.json()["code"] == "email_taken"


def test_validation_errors(as_admin: TestClient) -> None:
    r = as_admin.post("/api/v1/users", json={"email": "not-an-email", "displayName": "", "role": "admin"})
    assert r.status_code == 422 and r.json()["code"] == "validation_error"
    assert (
        as_admin.post("/api/v1/users", json={"email": "a@example.com", "displayName": "A", "role": "wizard"}).json()[
            "code"
        ]
        == "unknown_role"
    )
    assert (
        as_admin.post(
            "/api/v1/users",
            json={"email": "a@example.com", "displayName": "A", "role": "admin", "domainCodes": ["XYZ"]},
        ).json()["code"]
        == "unknown_domain"
    )


def test_weak_password_rejected(as_admin: TestClient) -> None:
    r = as_admin.post(
        "/api/v1/users", json={"email": "p@example.com", "displayName": "P", "role": "admin", "password": "short"}
    )
    assert r.status_code == 400 and r.json()["code"] == "weak_password"


def test_created_user_with_password_can_log_in(as_admin: TestClient, app) -> None:  # type: ignore[no-untyped-def]
    _create(as_admin, password=PASSWORD)
    with TestClient(app, headers={"X-Requested-With": "yrfp"}) as c:
        login(c, "new.user@example.com")
        assert c.get("/api/v1/auth/me").json()["role"] == "team_member"


def test_update_role_with_version_check(as_admin: TestClient, seeded: Seeded) -> None:
    uid = str(seeded.member.id)
    r = as_admin.patch(f"/api/v1/users/{uid}", json={"role": "manager"}, headers={"If-Match": "1"})
    assert r.status_code == 200 and r.json()["role"] == "manager" and r.json()["version"] == 2
    stale = as_admin.patch(f"/api/v1/users/{uid}", json={"role": "approver"}, headers={"If-Match": "1"})
    assert stale.status_code == 412 and stale.json()["code"] == "version_conflict"


def test_cannot_change_own_role_or_deactivate_self(as_admin: TestClient, seeded: Seeded) -> None:
    uid = str(seeded.admin.id)
    assert as_admin.patch(f"/api/v1/users/{uid}", json={"role": "manager"}).json()["code"] == "self_role_change"
    assert as_admin.patch(f"/api/v1/users/{uid}", json={"isActive": False}).json()["code"] == "self_deactivate"


def test_last_active_admin_cannot_be_demoted_or_deactivated(client: TestClient, seeded: Seeded, app) -> None:  # type: ignore[no-untyped-def]
    # Give Manager the manage_users permission so someone other than the only Admin can act on the Admin.
    login(client, seeded.admin.email)
    client.put("/api/v1/permissions", json={"role": "manager", "permission": "manage_users", "enabled": True})
    with TestClient(app, headers={"X-Requested-With": "yrfp"}) as mgr:
        login(mgr, seeded.manager.email)
        r = mgr.patch(f"/api/v1/users/{seeded.admin.id}", json={"role": "manager"})
        assert r.status_code == 409 and r.json()["code"] == "last_admin"
        r = mgr.patch(f"/api/v1/users/{seeded.admin.id}", json={"isActive": False})
        assert r.status_code == 409 and r.json()["code"] == "last_admin"
    # With a second active Admin, demoting the first is allowed.
    _create(client, email="admin2@example.com", role="admin")
    with TestClient(app, headers={"X-Requested-With": "yrfp"}) as mgr:
        login(mgr, seeded.manager.email)
        assert mgr.patch(f"/api/v1/users/{seeded.admin.id}", json={"role": "manager"}).status_code == 200


def test_deactivation_revokes_sessions(as_admin: TestClient, seeded: Seeded, app) -> None:  # type: ignore[no-untyped-def]
    with TestClient(app, headers={"X-Requested-With": "yrfp"}) as member:
        login(member, seeded.member.email)
        assert member.get("/api/v1/auth/me").status_code == 200
        assert as_admin.patch(f"/api/v1/users/{seeded.member.id}", json={"isActive": False}).status_code == 200
        assert member.get("/api/v1/auth/me").status_code == 401


def test_set_domains(as_admin: TestClient, seeded: Seeded, db: Session) -> None:
    r = as_admin.put(f"/api/v1/users/{seeded.approver.id}/domains", json={"domainCodes": ["RSBM"]})
    assert [d["code"] for d in r.json()["domains"]] == ["RSBM"]
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "user.domains_update")).scalar_one()
    assert ev.before == {"domains": []} and ev.after == {"domains": ["RSBM"]}


def test_get_unknown_user_is_404(as_admin: TestClient) -> None:
    r = as_admin.get("/api/v1/users/00000000-0000-7000-8000-000000000000")
    assert r.status_code == 404 and r.json()["code"] == "not_found"
