from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.conftest import Seeded, login
from yrfp.auth.principal import Principal
from yrfp.models import AuditEvent, BusinessDomain

# ---------------------------------------------------------------- business domains


def test_member_sees_only_own_domain(client: TestClient, seeded: Seeded) -> None:
    login(client, seeded.member.email)  # DES only
    assert [d["code"] for d in client.get("/api/v1/domains").json()] == ["DES"]


def test_user_without_domains_sees_none(client: TestClient, seeded: Seeded) -> None:
    login(client, seeded.approver.email)
    assert client.get("/api/v1/domains").json() == []


def test_admin_sees_all_domains_with_membership_flag(as_admin: TestClient) -> None:
    codes = {d["code"]: d["isMember"] for d in as_admin.get("/api/v1/domains").json()}
    assert codes == {"DES": True, "RSBM": True}


def test_domain_filter_is_applied_in_sql(seeded: Seeded, db: Session) -> None:
    """The helper every domain-scoped query must use: restricts rows in SQL, empty set -> no rows."""
    base = dict(
        user_id=uuid.uuid4(),
        tenant_id=seeded.tenant_id,
        email="x",
        display_name="x",
        role_key="x",
        permissions=frozenset(),
    )
    des_only = Principal(**base, domain_ids=frozenset({seeded.des_id}))  # type: ignore[arg-type]
    nobody = Principal(**base, domain_ids=frozenset())  # type: ignore[arg-type]
    rows = db.execute(select(BusinessDomain.code).where(des_only.domain_filter(BusinessDomain.id))).scalars().all()
    assert rows == ["DES"]
    assert db.execute(select(BusinessDomain.code).where(nobody.domain_filter(BusinessDomain.id))).all() == []
    from yrfp.core.errors import NotFound

    with pytest.raises(NotFound):
        des_only.require_domain(seeded.rsbm_id)


# ---------------------------------------------------------------- tenant settings


def test_any_user_can_read_settings_but_only_admin_can_change(client: TestClient, seeded: Seeded) -> None:
    login(client, seeded.member.email)
    s = client.get("/api/v1/settings/tenant").json()
    assert s["respondingCompany"] == "Yokogawa" and s["sidebarColor"] == "#003F5C"
    assert client.patch("/api/v1/settings/tenant", json={"brandName": "X"}).status_code == 403


def test_update_settings_validates_and_audits_diff(as_admin: TestClient, db: Session) -> None:
    assert as_admin.patch("/api/v1/settings/tenant", json={"accentColor": "teal"}).status_code == 422
    assert as_admin.patch("/api/v1/settings/tenant", json={"featureFlags": {"rocket": True}}).status_code == 422
    assert as_admin.patch("/api/v1/settings/tenant", json={"signupDomains": ["bad domain"]}).status_code == 422
    r = as_admin.patch(
        "/api/v1/settings/tenant",
        headers={"If-Match": "1"},
        json={
            "brandName": "Yokogawa RFP",
            "accentColor": "#0aa1d1",
            "signupDomains": ["Example.COM", "example.com"],
            "featureFlags": {"anomalyCheck": True},
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["accentColor"] == "#0AA1D1" and body["signupDomains"] == ["example.com"]
    assert body["featureFlags"] == {"anomalyCheck": True} and body["version"] == 2
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "tenant_settings.update")).scalar_one()
    assert ev.before["brand_name"] == "RFP Platform" and ev.after["brand_name"] == "Yokogawa RFP"
    stale = as_admin.patch("/api/v1/settings/tenant", headers={"If-Match": "1"}, json={"brandName": "Z"})
    assert stale.status_code == 412


# ---------------------------------------------------------------- audit


def test_audit_log_is_append_only(as_admin: TestClient, db: Session) -> None:
    assert db.execute(select(AuditEvent)).first() is not None  # the login above was audited
    for stmt in ("UPDATE audit_events SET action = 'tampered'", "DELETE FROM audit_events", "TRUNCATE audit_events"):
        with pytest.raises(DBAPIError, match="append-only"):
            db.execute(text(stmt))
        db.rollback()


def test_audit_endpoint_requires_permission(client: TestClient, seeded: Seeded) -> None:
    login(client, seeded.manager.email)
    assert client.get("/api/v1/audit").status_code == 403


def test_audit_endpoint_lists_events(as_admin: TestClient) -> None:
    page = as_admin.get("/api/v1/audit", params={"action": "auth.login"}).json()
    assert page["total"] == 1 and page["items"][0]["actorName"] == "Ada Admin"
