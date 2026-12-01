"""Role/permission enforcement (backend is the authority, not the UI)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import Seeded, login
from yrfp.models import AuditEvent

# Emplay's matrix as observed live on 1 Dec 2026 (admin/manager/team_member/approver).
EMPLAY_MATRIX = {
    "create_rfp": (1, 1, 0, 0),
    "edit_sections": (1, 1, 1, 0),
    "submit_for_review": (1, 1, 1, 0),
    "approve_rfp": (1, 0, 0, 1),
    "assign_sections": (1, 1, 0, 0),
    "view_analytics": (1, 1, 0, 0),
    "manage_users": (1, 0, 0, 0),
    "export_rfp": (1, 1, 0, 1),
}


def test_default_matrix_matches_emplay(as_admin: TestClient) -> None:
    m = as_admin.get("/api/v1/permissions").json()
    assert [r["key"] for r in m["roles"]] == ["admin", "manager", "team_member", "approver"]
    rows = {p["key"]: p for p in m["permissions"]}
    for key, expected in EMPLAY_MATRIX.items():
        got = tuple(int(rows[key]["roles"][r]) for r in ("admin", "manager", "team_member", "approver"))
        assert got == expected, key
        assert rows[key]["yokogawa"] is False
    assert rows["view_audit"]["yokogawa"] is True


@pytest.mark.parametrize("who", ["manager", "member", "approver"])
def test_non_admins_cannot_manage_users(client: TestClient, seeded: Seeded, who: str) -> None:
    login(client, getattr(seeded, who).email)
    for method, path in [
        ("get", "/api/v1/users"),
        ("get", "/api/v1/permissions"),
        ("get", "/api/v1/roles"),
        ("post", "/api/v1/users"),
    ]:
        r = client.request(method, path, json={"email": "x@example.com", "displayName": "x", "role": "admin"})
        assert r.status_code == 403, (who, path)
        assert r.json()["code"] == "permission_denied"


def test_granting_permission_takes_effect_immediately(client: TestClient, seeded: Seeded) -> None:
    login(client, seeded.admin.email)
    r = client.put("/api/v1/permissions", json={"role": "manager", "permission": "manage_users", "enabled": True})
    assert r.status_code == 200
    client.post("/api/v1/auth/logout")
    login(client, seeded.manager.email)
    assert client.get("/api/v1/users").status_code == 200


def test_revoking_permission_takes_effect_on_existing_session(client: TestClient, seeded: Seeded, app) -> None:  # type: ignore[no-untyped-def]
    login(client, seeded.admin.email)
    client.put("/api/v1/permissions", json={"role": "manager", "permission": "manage_users", "enabled": True})
    with TestClient(app, headers={"X-Requested-With": "yrfp"}) as mgr:
        login(mgr, seeded.manager.email)
        assert mgr.get("/api/v1/users").status_code == 200
        client.put("/api/v1/permissions", json={"role": "manager", "permission": "manage_users", "enabled": False})
        assert mgr.get("/api/v1/users").status_code == 403


def test_admin_lockout_permissions_cannot_be_removed(as_admin: TestClient) -> None:
    r = as_admin.put("/api/v1/permissions", json={"role": "admin", "permission": "manage_users", "enabled": False})
    assert r.status_code == 409 and r.json()["code"] == "locked_permission"


def test_permission_change_is_audited(as_admin: TestClient, db: Session) -> None:
    as_admin.put("/api/v1/permissions", json={"role": "approver", "permission": "view_analytics", "enabled": True})
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "permission.update")).scalar_one()
    assert ev.entity_id == "approver:view_analytics"
    assert ev.before == {"enabled": False} and ev.after == {"enabled": True}


def test_unknown_role_or_permission(as_admin: TestClient) -> None:
    assert (
        as_admin.put(
            "/api/v1/permissions", json={"role": "ghost", "permission": "manage_users", "enabled": True}
        ).status_code
        == 400
    )
    assert (
        as_admin.put("/api/v1/permissions", json={"role": "manager", "permission": "fly", "enabled": True}).status_code
        == 400
    )
