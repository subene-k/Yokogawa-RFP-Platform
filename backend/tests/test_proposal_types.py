"""Proposal types (DES-Blending, DES-TMS, RSBM), joint RFPs across domains and type-specific AI context."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import Seeded, _make_user, login
from tests.factories import create_rfp
from tests.test_summary import SPEC, FakeGateway, gateway  # noqa: F401 - fixture re-export
from yrfp.models import AuditEvent, RfpProposalType


def _as(app, email: str) -> TestClient:  # type: ignore[no-untyped-def]
    c = TestClient(app, headers={"X-Requested-With": "yrfp"})
    login(c, email)
    return c


def _codes(rfp: dict) -> list[str]:  # type: ignore[type-arg]
    return [t["code"] for t in rfp["proposalTypes"]]


def _domains(rfp: dict) -> set[str]:  # type: ignore[type-arg]
    return {d["code"] for d in rfp["domains"]}


# ---------------------------------------------------------------- catalogue


def test_catalogue_is_scoped_to_the_callers_domains(app, as_admin: TestClient, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    all_types = as_admin.get("/api/v1/proposal-types").json()
    assert [(t["code"], t["domainCode"]) for t in all_types] == [
        ("DES-BLENDING", "DES"),
        ("DES-TMS", "DES"),
        ("RSBM", "RSBM"),
    ]
    assert all(t["aiContext"] for t in all_types)
    member = _as(app, seeded.member.email)  # DES only
    assert [t["code"] for t in member.get("/api/v1/proposal-types").json()] == ["DES-BLENDING", "DES-TMS"]
    manager = _as(app, seeded.manager.email)  # RSBM only, no manage_settings
    assert [t["code"] for t in manager.get("/api/v1/proposal-types").json()] == ["RSBM"]


def test_only_admins_edit_the_catalogue_and_inactive_types_cannot_be_selected(
    app,
    as_admin: TestClient,
    seeded: Seeded,
    db: Session,  # type: ignore[no-untyped-def]
) -> None:
    r = as_admin.post(
        "/api/v1/proposal-types",
        json={"code": "des-scm", "name": "DES - Supply chain", "domainCode": "DES", "aiContext": "Planning."},
    )
    assert r.status_code == 201 and r.json()["code"] == "DES-SCM"
    assert (
        as_admin.post(
            "/api/v1/proposal-types", json={"code": "DES-SCM", "name": "Again", "domainCode": "DES"}
        ).status_code
        == 409
    )
    manager = _as(app, seeded.manager.email)
    assert (
        manager.post("/api/v1/proposal-types", json={"code": "X1", "name": "X", "domainCode": "RSBM"}).status_code
        == 403
    )
    tid = r.json()["id"]
    assert manager.patch(f"/api/v1/proposal-types/{tid}", json={"isActive": False}).status_code == 403

    r = as_admin.patch(f"/api/v1/proposal-types/{tid}", json={"isActive": False, "name": "DES - SCM (old)"})
    assert r.status_code == 200 and r.json()["isActive"] is False
    assert "DES-SCM" not in [t["code"] for t in as_admin.get("/api/v1/proposal-types").json()]
    assert "DES-SCM" in [t["code"] for t in as_admin.get("/api/v1/proposal-types?includeInactive=true").json()]
    err = create_rfp(as_admin, types=["DES-SCM"], expect=400)
    assert err["code"] == "proposal_type_not_permitted"
    assert {"proposal_type.create", "proposal_type.update"} <= set(db.execute(select(AuditEvent.action)).scalars())


# ---------------------------------------------------------------- create


def test_create_with_one_or_more_types(as_admin: TestClient, db: Session) -> None:
    tms = create_rfp(as_admin, types=["DES-TMS"])["rfp"]
    assert tms["domain"]["code"] == "DES" and _codes(tms) == ["DES-TMS"] and _domains(tms) == {"DES"}

    both_des = create_rfp(as_admin, types=["des-tms", "DES-BLENDING", "DES-TMS"])["rfp"]
    assert _codes(both_des) == ["DES-BLENDING", "DES-TMS"]  # normalised, de-duplicated, catalogue order

    joint = create_rfp(as_admin, types=["RSBM", "DES-BLENDING"])["rfp"]
    assert joint["domain"]["code"] == "DES"  # lead domain = first type in catalogue order
    assert _codes(joint) == ["DES-BLENDING", "RSBM"] and _domains(joint) == {"DES", "RSBM"}
    audit = db.execute(select(AuditEvent).where(AuditEvent.action == "rfp.create")).scalars().all()
    assert sorted(a.after["proposal_types"] for a in audit)[-1] == ["DES-TMS"]  # type: ignore[index]


def test_create_validation(app, as_admin: TestClient, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    assert create_rfp(as_admin, types=[], expect=422)
    assert create_rfp(as_admin, types=["NOPE"], expect=400)["code"] == "proposal_type_not_permitted"
    err = create_rfp(as_admin, types=["DES-TMS"], businessDomain="RSBM", expect=400)
    assert err["code"] == "domain_type_mismatch"
    manager = _as(app, seeded.manager.email)  # RSBM only: cannot select a DES type
    assert create_rfp(manager, types=["DES-TMS", "RSBM"], expect=400)["code"] == "proposal_type_not_permitted"
    assert _codes(create_rfp(manager, types=["RSBM"])["rfp"]) == ["RSBM"]


def test_phase2_clients_sending_only_a_domain_still_work(as_admin: TestClient) -> None:
    rsbm = create_rfp(as_admin, domain="RSBM")["rfp"]
    assert _codes(rsbm) == ["RSBM"]  # the only RSBM type is picked automatically
    des = create_rfp(as_admin, domain="DES")["rfp"]
    assert _codes(des) == [] and _domains(des) == {"DES"}  # Blending vs TMS is not guessed


# ---------------------------------------------------------------- joint visibility


def test_joint_rfp_is_visible_to_users_of_either_domain(app, as_admin: TestClient, seeded: Seeded) -> None:  # type: ignore[no-untyped-def]
    joint = create_rfp(as_admin, types=["DES-TMS", "RSBM"], title="Joint tender")["rfp"]
    des_only = create_rfp(as_admin, types=["DES-BLENDING"], title="Blending tender")["rfp"]

    manager = _as(app, seeded.manager.email)  # RSBM, view_all_rfps
    titles = {i["title"] for i in manager.get("/api/v1/rfps").json()["items"]}
    assert "Joint tender" in titles and "Blending tender" not in titles
    assert manager.get(f"/api/v1/rfps/{joint['id']}").status_code == 200
    assert manager.get(f"/api/v1/rfps/{des_only['id']}").status_code == 404
    assert manager.get(f"/api/v1/rfps/{joint['id']}/summary").status_code == 200

    # Filters match any of the RFP's domains, and proposal types.
    rsbm_items = as_admin.get("/api/v1/rfps", params={"domain": "RSBM"}).json()["items"]
    assert [i["title"] for i in rsbm_items] == ["Joint tender"]
    blend = as_admin.get("/api/v1/rfps", params={"proposalType": "DES-BLENDING"}).json()["items"]
    assert [i["title"] for i in blend] == ["Blending tender"]
    counts = as_admin.get("/api/v1/home/counts", params={"domain": "RSBM"}).json()
    assert counts["total"] == 1

    # Team rules still apply: a DES team member who is not on the team does not see it.
    member = _as(app, seeded.member.email)
    assert member.get(f"/api/v1/rfps/{joint['id']}").status_code == 404


def test_team_and_owner_may_come_from_any_rfp_domain(
    app,
    as_admin: TestClient,
    seeded: Seeded,
    db: Session,  # type: ignore[no-untyped-def]
) -> None:
    rsbm_user = _make_user(
        db, seeded.tenant_id, "rsbm.member@example.com", "Rafa Rsbm", "team_member", [seeded.rsbm_id]
    )
    db.commit()
    joint = create_rfp(as_admin, types=["DES-TMS", "RSBM"])["rfp"]
    des_only = create_rfp(as_admin, types=["DES-TMS"])["rfp"]

    users = as_admin.get("/api/v1/rfps/assignable-users", params=[("domain", "DES"), ("domain", "RSBM")]).json()
    emails = {u["email"] for u in users}
    assert {seeded.member.email, seeded.manager.email, "rsbm.member@example.com"} <= emails
    assert seeded.approver.email not in emails

    add = {"userId": str(rsbm_user.id), "role": "contributor"}
    assert as_admin.put(f"/api/v1/rfps/{joint['id']}/members", json=add).status_code == 200
    r = as_admin.put(f"/api/v1/rfps/{des_only['id']}/members", json=add)
    assert r.status_code == 400 and r.json()["code"] == "user_not_in_domain"
    # The RSBM team member now sees the joint RFP (and only that one).
    rsbm = _as(app, "rsbm.member@example.com")
    assert [i["id"] for i in rsbm.get("/api/v1/rfps").json()["items"]] == [joint["id"]]

    # An RSBM user can own a joint RFP created with them as owner.
    other = create_rfp(as_admin, types=["DES-TMS", "RSBM"], ownerId=str(rsbm_user.id))["rfp"]
    assert other["owner"]["id"] == str(rsbm_user.id)


# ---------------------------------------------------------------- changing types


def test_changing_types_rules(app, as_admin: TestClient, seeded: Seeded, db: Session) -> None:  # type: ignore[no-untyped-def]
    rfp = create_rfp(as_admin, types=["DES-TMS"])["rfp"]
    url = f"/api/v1/rfps/{rfp['id']}"

    r = as_admin.patch(url, json={"proposalTypes": ["DES-TMS", "RSBM"]})
    assert r.status_code == 200 and _codes(r.json()) == ["DES-TMS", "RSBM"] and r.json()["version"] == 2
    manager = _as(app, seeded.manager.email)
    assert manager.get(url).status_code == 200  # now visible in RSBM

    # The lead domain (DES) is fixed: at least one DES type must stay.
    r = as_admin.patch(url, json={"proposalTypes": ["RSBM"]})
    assert r.status_code == 409 and r.json()["code"] == "lead_domain_required"
    assert as_admin.patch(url, json={"proposalTypes": []}).status_code == 422

    # Removing RSBM while an RSBM-only person is on the team is refused.
    assert (
        as_admin.put(f"{url}/members", json={"userId": str(seeded.manager.id), "role": "reviewer"}).status_code == 200
    )
    r = as_admin.patch(url, json={"proposalTypes": ["DES-TMS"]})
    assert r.status_code == 409 and r.json()["code"] == "team_outside_domains"
    assert as_admin.delete(f"{url}/members/{seeded.manager.id}").status_code == 200
    r = as_admin.patch(url, json={"proposalTypes": ["DES-BLENDING"]})
    assert r.status_code == 200 and _codes(r.json()) == ["DES-BLENDING"]
    assert manager.get(url).status_code == 404

    upd = db.execute(select(AuditEvent).where(AuditEvent.action == "rfp.update")).scalars().all()
    assert any(a.after and a.after.get("proposal_types") == ["DES-BLENDING"] for a in upd)


def test_users_change_only_types_of_their_own_domains(app, as_admin: TestClient, seeded: Seeded, db: Session) -> None:  # type: ignore[no-untyped-def]
    # The DES team member owns a joint RFP; RSBM is outside their domains and is kept as it is.
    rfp = create_rfp(as_admin, types=["DES-BLENDING", "RSBM"], ownerId=str(seeded.member.id))["rfp"]
    member = _as(app, seeded.member.email)
    r = member.patch(f"/api/v1/rfps/{rfp['id']}", json={"proposalTypes": ["DES-TMS"]})
    assert r.status_code == 200 and _codes(r.json()) == ["DES-TMS", "RSBM"]
    r = member.patch(f"/api/v1/rfps/{rfp['id']}", json={"proposalTypes": ["DES-TMS", "RSBM"]})
    assert r.status_code == 200 and r.json()["version"] == 2  # no change, no new version
    links = db.execute(select(RfpProposalType).where(RfpProposalType.rfp_id == rfp["id"])).scalars().all()
    assert len(links) == 2


# ---------------------------------------------------------------- AI context


def test_summary_prompt_uses_the_selected_types(as_admin: TestClient, gateway: FakeGateway) -> None:  # noqa: F811
    create_rfp(as_admin, types=["DES-BLENDING", "RSBM"], files=[("Spec.pdf", SPEC)])
    req = next(r for r in gateway.requests if r["skill"] == "rfp-summary")
    system, instruction = req["system"], req["instruction"]
    assert "Joint tender across business domains" in system
    assert "DES - Blending (DES)" in system and "Blend Property Control" in system
    assert "RSBM (RSBM)" in system and "ProSafe-RS" in system
    assert "terminal automation (TAS" not in system  # TMS context is not sent for a Blending + RSBM tender
    assert "proposal type(s): DES - Blending, RSBM" in instruction


def test_summary_prompt_for_tms_only(as_admin: TestClient, gateway: FakeGateway) -> None:  # noqa: F811
    create_rfp(as_admin, types=["DES-TMS"], files=[("Spec.pdf", SPEC)])
    req = next(r for r in gateway.requests if r["skill"] == "rfp-summary")
    assert "Terminal Management System" in req["system"] and "Joint tender" not in req["system"]
    assert "Blend Property Control" not in req["system"]
