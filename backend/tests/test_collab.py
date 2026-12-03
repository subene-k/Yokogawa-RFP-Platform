"""Phase 7: assignments (per-user progress, overdue, review queue, domain filter), reassignment, review requests,
review history, notifications (in-app + e-mail) and the audit viewer. Fictional data only."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any, ClassVar

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import Seeded, _make_user
from tests.factories import create_rfp
from tests.test_library import user_client
from yrfp.core.config import get_settings
from yrfp.models import AuditEvent, Notification, TenantSettings, User


def _sec(c: TestClient, rid: str, name: str) -> str:
    r = c.post(f"/api/v1/rfps/{rid}/sections", json={"name": name, "requirementText": f"{name} shall be provided."})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _assign(c: TestClient, sid: str, user: User, role: str) -> None:
    r = c.post(f"/api/v1/sections/{sid}/assignees", json={"userId": str(user.id), "role": role})
    assert r.status_code == 200, r.text


@pytest.fixture
def team(db: Session, seeded: Seeded) -> dict[str, User]:
    des = seeded.des_id
    users = {
        "ana": _make_user(db, seeded.tenant_id, "ana@example.com", "Ana Writer", "team_member", [des]),
        "ben": _make_user(db, seeded.tenant_id, "ben@example.com", "Ben Writer", "team_member", [des]),
        "rui": _make_user(db, seeded.tenant_id, "rui@example.com", "Rui Reviewer", "approver", [des]),
    }
    db.commit()
    return users


def _notes(db: Session, user: User) -> list[Notification]:
    db.expire_all()
    return list(
        db.execute(
            select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at)
        ).scalars()
    )


# ---------------------------------------------------------------------------------------------- assignments


def test_assignments_progress_overdue_queue_and_domain_filter(
    app, as_admin: TestClient, seeded: Seeded, team: dict[str, User], db: Session
) -> None:  # type: ignore[no-untyped-def]
    rid = create_rfp(as_admin, types=["DES-TMS"], customer="Fictional Port")["rfp"]["id"]
    s1, s2, s3 = (_sec(as_admin, rid, n) for n in ("Overfill", "Arabic HMI", "Training"))
    _assign(as_admin, s1, team["ana"], "owner")
    _assign(as_admin, s2, team["ana"], "contributor")
    _assign(as_admin, s3, team["ben"], "owner")
    _assign(as_admin, s1, team["rui"], "reviewer")
    yesterday = (datetime.now(UTC) - timedelta(days=1)).date().isoformat()
    assert as_admin.put(f"/api/v1/sections/{s2}/target-date", json={"targetDate": yesterday}).status_code == 200
    ana = user_client(app, team["ana"].email)
    assert (
        ana.post(f"/api/v1/sections/{s1}/responses", json={"body": "We supply SIL 2 overfill protection."}).status_code
        == 201
    )
    assert ana.post(f"/api/v1/sections/{s1}/submit").status_code == 200

    out = as_admin.get("/api/v1/assignments", params={"rfpId": rid}).json()
    rows = {r["user"]["displayName"]: r for r in out["rows"]}
    a = rows["Ana Writer"]
    # Progress counts only Ana's own sections (s1 answered, s2 not), not the whole RFP.
    assert (a["total"], a["drafted"], a["approved"], a["overdue"]) == (2, 1, 0, 1)
    assert a["roles"] == ["contributor", "owner"] and a["customer"] == "Fictional Port" and a["domainCode"] == "DES"
    assert a["nextDue"] == yesterday and a["canReassign"]
    assert {x["name"]: x["overdue"] for x in a["sections"]} == {"Overfill": False, "Arabic HMI": True}
    assert rows["Ben Writer"]["total"] == 1 and rows["Ben Writer"]["drafted"] == 0
    assert rows["Rui Reviewer"]["reviewQueue"] == 1  # s1 is submitted and Rui reviews it
    # Filters: me, overdue, role, customer.
    mine = ana.get("/api/v1/assignments", params={"assignee": "me"}).json()["rows"]
    assert [r["user"]["displayName"] for r in mine] == ["Ana Writer"] and not mine[0]["canReassign"]
    late = as_admin.get("/api/v1/assignments", params={"overdue": True}).json()["rows"]
    # Ana, and the admin who created the sections (owner of "Arabic HMI" by default), have the overdue section.
    assert "Ana Writer" in [r["user"]["displayName"] for r in late] and all(r["overdue"] > 0 for r in late)
    assert "Ben Writer" not in [r["user"]["displayName"] for r in late]
    assert {
        r["user"]["displayName"]
        for r in as_admin.get("/api/v1/assignments", params={"role": "reviewer"}).json()["rows"]
    } == {"Rui Reviewer"}
    assert as_admin.get("/api/v1/assignments", params={"customer": "Other"}).json()["rows"] == []
    assert "Fictional Port" in out["customers"] and {"Ana Writer", "Ben Writer"} <= {u["label"] for u in out["users"]}
    # An RSBM-only user sees no DES rows at all.
    rsbm = user_client(app, seeded.manager.email)
    assert rsbm.get("/api/v1/assignments").json()["rows"] == []


def test_reassign_moves_work_notifies_once_and_is_permission_checked(
    app, as_admin: TestClient, seeded: Seeded, team: dict[str, User], db: Session
) -> None:  # type: ignore[no-untyped-def]
    rid = create_rfp(as_admin, types=["DES-TMS"])["rfp"]["id"]
    s1, s2 = _sec(as_admin, rid, "A"), _sec(as_admin, rid, "B")
    _assign(as_admin, s1, team["ana"], "owner")
    _assign(as_admin, s2, team["ana"], "contributor")
    ben = user_client(app, team["ben"].email)
    body = {"rfpId": rid, "fromUserId": str(team["ana"].id), "toUserId": str(team["ben"].id)}
    assert ben.post("/api/v1/assignments/reassign", json=body).status_code in (403, 404)
    # The target must belong to the RFP's domain.
    bad = as_admin.post("/api/v1/assignments/reassign", json={**body, "toUserId": str(seeded.manager.id)})
    assert bad.status_code in (400, 409, 422)
    before = len(_notes(db, team["ben"]))
    r = as_admin.post("/api/v1/assignments/reassign", json=body)
    assert r.status_code == 200 and r.json()["moved"] == 2
    rows = {
        x["user"]["displayName"]: x for x in as_admin.get("/api/v1/assignments", params={"rfpId": rid}).json()["rows"]
    }
    assert "Ana Writer" not in rows and rows["Ben Writer"]["roles"] == ["contributor", "owner"]
    new = _notes(db, team["ben"])[before:]
    assert [n.kind for n in new] == ["section_reassigned"] and "2 section(s)" in new[0].title
    assert db.execute(select(AuditEvent).where(AuditEvent.action == "assignments.reassigned")).scalars().first()


def test_review_flow_notifications_and_history(
    app, as_admin: TestClient, seeded: Seeded, team: dict[str, User], db: Session
) -> None:  # type: ignore[no-untyped-def]
    rid = create_rfp(as_admin, types=["DES-TMS"])["rfp"]["id"]
    sid = _sec(as_admin, rid, "Overfill")
    _assign(as_admin, sid, team["ana"], "contributor")
    assert [n.kind for n in _notes(db, team["ana"])] == ["section_assigned"]
    ana = user_client(app, team["ana"].email)
    ana.post(f"/api/v1/sections/{sid}/responses", json={"body": "SIL 2 certified."})
    # Request a review from Rui: Rui becomes reviewer and is notified; never to yourself.
    assert ana.post(f"/api/v1/sections/{sid}/request-review", json={"userId": str(team["ana"].id)}).status_code == 409
    assert (
        ana.post(
            f"/api/v1/sections/{sid}/request-review",
            json={"userId": str(team["rui"].id), "message": "Please check SIL"},
        ).status_code
        == 204
    )
    rui_notes = _notes(db, team["rui"])
    assert [n.kind for n in rui_notes] == ["review_requested"] and rui_notes[0].body == "Please check SIL"
    # Submit -> reviewers and the RFP owner (admin) are told; the author is not.
    assert ana.post(f"/api/v1/sections/{sid}/submit").status_code == 200
    assert [n.kind for n in _notes(db, team["rui"])][-1] == "review_requested"
    assert [n.kind for n in _notes(db, seeded.admin)][-1] == "review_requested"
    assert all(n.kind != "review_requested" for n in _notes(db, team["ana"]))
    # Changes requested -> author with the reason; comment -> everyone on the section except the commenter.
    rui = user_client(app, team["rui"].email)
    assert (
        rui.post(f"/api/v1/sections/{sid}/request-changes", json={"comment": "Cite the certificate."}).status_code
        == 200
    )
    last = _notes(db, team["ana"])[-1]
    assert last.kind == "changes_requested" and last.body == "Cite the certificate." and last.link.endswith(sid)
    rui.post(f"/api/v1/sections/{sid}/comments", json={"body": "Certificate is in the library."})
    assert _notes(db, team["ana"])[-1].kind == "comment_added"
    assert all(n.kind != "comment_added" for n in _notes(db, team["rui"]))
    ana.post(f"/api/v1/sections/{sid}/responses", json={"body": "SIL 2 certified (certificate attached)."})
    ana.post(f"/api/v1/sections/{sid}/submit")
    assert rui.post(f"/api/v1/sections/{sid}/approve", json={}).status_code == 200
    assert _notes(db, team["ana"])[-1].kind == "section_approved"
    hist = as_admin.get(f"/api/v1/rfps/{rid}/reviews").json()
    assert [h["action"] for h in hist] == ["approve", "submit", "request_changes", "submit"]
    assert hist[2]["comment"] == "Cite the certificate." and hist[0]["actor"]["displayName"] == "Rui Reviewer"

    # In-app list: own notifications only, unread count, mark read.
    page = ana.get("/api/v1/notifications").json()
    assert (
        page["unread"] == page["total"] == len(_notes(db, team["ana"]))
        and page["items"][0]["kind"] == "section_approved"
    )
    first = page["items"][0]["id"]
    assert ana.post("/api/v1/notifications/read", json={"ids": [first]}).json()["marked"] == 1
    assert rui.post("/api/v1/notifications/read", json={"ids": [page["items"][1]["id"]]}).json()["marked"] == 0
    assert ana.get("/api/v1/notifications", params={"unreadOnly": True}).json()["total"] == page["total"] - 1
    ana.post("/api/v1/notifications/read", json={"all": True})
    assert ana.get("/api/v1/notifications").json()["unread"] == 0


# ---------------------------------------------------------------------------------------------- e-mail


class FakeSMTP:
    sent: ClassVar[list[EmailMessage]] = []
    fail: ClassVar[bool] = False

    def __init__(self, host: str, port: int, timeout: int) -> None:
        if FakeSMTP.fail:
            raise OSError("connection refused")

    def send_message(self, msg: EmailMessage) -> None:
        FakeSMTP.sent.append(msg)

    def quit(self) -> None: ...


def test_notification_emails_sent_skipped_and_failed(
    app, as_admin: TestClient, seeded: Seeded, team: dict[str, User], db: Session, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    import smtplib

    settings = get_settings()
    rid = create_rfp(as_admin, types=["DES-TMS"], title="Fictional Jetty TMS")["rfp"]["id"]
    s1 = _sec(as_admin, rid, "Overfill")
    _assign(as_admin, s1, team["ana"], "owner")  # no SMTP configured -> skipped (in-app only)
    assert _notes(db, team["ana"])[-1].email_status == "skipped"

    FakeSMTP.sent, FakeSMTP.fail = [], False
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(settings, "smtp_host", "mail.test")
    monkeypatch.setattr(settings, "public_base_url", "https://rfp.example.com")
    s2 = _sec(as_admin, rid, "Training")
    _assign(as_admin, s2, team["ana"], "owner")
    n = _notes(db, team["ana"])[-1]
    assert n.email_status == "sent" and n.emailed_at is not None
    msg = FakeSMTP.sent[-1]
    assert msg["To"] == "Ana Writer <ana@example.com>" and "Assigned as owner" in msg["Subject"]
    assert f"https://rfp.example.com/rfps/{rid}/sections/{s2}" in msg.get_content()

    FakeSMTP.fail = True
    _assign(as_admin, _sec(as_admin, rid, "Spares"), team["ana"], "owner")
    n = _notes(db, team["ana"])[-1]
    assert n.email_status == "failed" and n.email_error == "OSError"

    FakeSMTP.fail = False
    ts = db.get(TenantSettings, seeded.tenant_id)
    assert ts is not None
    ts.notifications_enabled = False
    db.commit()
    _assign(as_admin, _sec(as_admin, rid, "Warranty"), team["ana"], "owner")
    assert _notes(db, team["ana"])[-1].email_status == "skipped"  # tenant switched e-mails off


# ---------------------------------------------------------------------------------------------- audit viewer


def test_audit_viewer_filters_and_csv(
    app, as_admin: TestClient, seeded: Seeded, team: dict[str, User], db: Session
) -> None:  # type: ignore[no-untyped-def]
    rid = create_rfp(as_admin, types=["DES-TMS"], title="=Formula title")["rfp"]["id"]
    sid = _sec(as_admin, rid, "Overfill")
    _assign(as_admin, sid, team["ana"], "owner")
    all_ = as_admin.get("/api/v1/audit", params={"pageSize": 200}).json()
    assert all_["total"] > 0 and all_["items"][0]["createdAt"] >= all_["items"][-1]["createdAt"]
    sec = as_admin.get("/api/v1/audit", params={"action": "section."}).json()["items"]
    assert sec and all(e["action"].startswith("section.") for e in sec)
    exact = as_admin.get("/api/v1/audit", params={"action": "section.assign"}).json()["items"]
    assert exact and {e["action"] for e in exact} == {"section.assign"} and exact[0]["domainCode"] == "DES"
    mine = as_admin.get("/api/v1/audit", params={"actor": str(seeded.admin.id)}).json()["items"]
    assert mine and all(e["actorName"] == seeded.admin.display_name for e in mine)
    assert as_admin.get("/api/v1/audit", params={"domain": "RSBM", "action": "section.assign"}).json()["total"] == 0
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
    assert as_admin.get("/api/v1/audit", params={"from": tomorrow}).json()["total"] == 0
    assert "section.assign" in as_admin.get("/api/v1/audit/actions").json()
    csv_resp = as_admin.get("/api/v1/audit/export.csv", params={"action": "rfp."})
    assert csv_resp.status_code == 200 and csv_resp.headers["content-type"].startswith("text/csv")
    rows: list[list[Any]] = list(csv.reader(io.StringIO(csv_resp.content.decode("utf-8-sig"))))
    assert rows[0][0] == "time (UTC)" and len(rows) > 1
    assert not any(cell.startswith("=") for row in rows[1:] for cell in row)  # formula-injection guard
    member = user_client(app, team["ana"].email)
    assert member.get("/api/v1/audit").status_code == 403
    assert member.get("/api/v1/audit/export.csv").status_code == 403


# ---------------------------------------------------------------------------------------------- preferences (Q-51)


def test_email_preferences_opt_out_keeps_in_app(
    app, as_admin: TestClient, seeded: Seeded, team: dict[str, User], db: Session, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    import smtplib

    settings = get_settings()
    FakeSMTP.sent, FakeSMTP.fail = [], False
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(settings, "smtp_host", "mail.test")
    ana = user_client(app, "ana@example.com")
    prefs = ana.get("/api/v1/notifications/preferences").json()
    assert prefs["emailEnabled"] is True and prefs["remindersEnabled"] is True and prefs["emailConfigured"] is True
    assert "due_soon" in prefs["kinds"] and prefs["emailKindsOff"] == []
    bad = ana.put("/api/v1/notifications/preferences", json={"emailEnabled": True, "emailKindsOff": ["nope"]})
    assert bad.status_code == 400

    r = ana.put(
        "/api/v1/notifications/preferences",
        json={"emailEnabled": True, "emailKindsOff": ["section_assigned"], "remindersEnabled": True},
    )
    assert r.status_code == 200 and r.json()["emailKindsOff"] == ["section_assigned"]
    rid = create_rfp(as_admin, types=["DES-TMS"], title="Fictional Pref TMS")["rfp"]["id"]
    _assign(as_admin, _sec(as_admin, rid, "Overfill"), team["ana"], "owner")
    n = _notes(db, team["ana"])[-1]
    assert n.kind == "section_assigned" and n.email_status == "skipped" and n.email_error == "user_opt_out"
    assert ana.get("/api/v1/notifications").json()["unread"] == 1  # still in-app

    ana.put("/api/v1/notifications/preferences", json={"emailEnabled": False, "emailKindsOff": []})
    sid = _sec(as_admin, rid, "Spares")
    _assign(as_admin, sid, team["ana"], "contributor")
    as_admin.post(f"/api/v1/sections/{sid}/comments", json={"body": "Please add the spares list."})
    assert all(x.email_status == "skipped" for x in _notes(db, team["ana"]))
    assert not FakeSMTP.sent
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "notification_preferences.update")).scalars().all()
    assert len(ev) == 2 and {"emailEnabled": False, "emailKindsOff": [], "remindersEnabled": True} in [
        e.after for e in ev
    ]


# ---------------------------------------------------------------------------------------------- reminders (Q-52)


def test_due_reminders_grouped_once_and_respect_preferences(
    app, as_admin: TestClient, seeded: Seeded, team: dict[str, User], db: Session
) -> None:  # type: ignore[no-untyped-def]
    from datetime import date

    from yrfp.collab import reminders

    today = date(2027, 3, 10)
    rid = create_rfp(as_admin, types=["DES-TMS"], title="Fictional Reminder TMS")["rfp"]["id"]
    soon1, soon2, late, far, done = (_sec(as_admin, rid, n) for n in ("Overfill", "Bays", "Spares", "Docs", "Done"))
    dates = {soon1: "2027-03-11", soon2: "2027-03-12", late: "2027-03-01", far: "2027-04-30", done: "2027-03-11"}
    for sid, d in dates.items():
        _assign(as_admin, sid, team["ana"], "owner")
        assert as_admin.put(f"/api/v1/sections/{sid}/target-date", json={"targetDate": d}).status_code == 200
    _assign(as_admin, soon1, team["rui"], "reviewer")  # reviewers get no due reminders
    _assign(as_admin, soon1, team["ben"], "contributor")
    from yrfp.models import Section

    sec = db.get(Section, __import__("uuid").UUID(done))
    assert sec is not None
    sec.status = "approved"
    db.commit()

    counts = reminders.send_due_reminders(db, days=2, today=today)
    assert counts == {"due_soon": 2, "overdue": 1}  # ana (2 sections, grouped) + ben; ana overdue (1)
    ana = [n for n in _notes(db, team["ana"]) if n.kind in ("due_soon", "overdue")]
    soon = next(n for n in ana if n.kind == "due_soon")
    assert soon.title == "Due soon: 2 sections in Fictional Reminder TMS" and soon.link == f"/rfps/{rid}"
    assert "Overfill (due 2027-03-11)" in soon.body and "Bays (due 2027-03-12)" in soon.body
    over = next(n for n in ana if n.kind == "overdue")
    assert over.section_id is not None and str(over.section_id) == late and over.actor_id is None
    assert not [n for n in _notes(db, team["rui"]) if n.kind in ("due_soon", "overdue")]

    assert reminders.send_due_reminders(db, days=2, today=today) == {"due_soon": 0, "overdue": 0}  # never twice
    # A moved due date is a new reminder; a user who switched reminders off gets none.
    ben = user_client(app, "ben@example.com")
    ben.put("/api/v1/notifications/preferences", json={"emailEnabled": True, "remindersEnabled": False})
    as_admin.put(f"/api/v1/sections/{soon2}/target-date", json={"targetDate": "2027-03-11"})
    assert reminders.send_due_reminders(db, days=2, today=today) == {"due_soon": 1, "overdue": 0}


# ---------------------------------------------------------------------------------------------- Mandrill (Q-53)


def test_mandrill_transport_payload_and_outcomes(
    app, as_admin: TestClient, seeded: Seeded, team: dict[str, User], db: Session, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    import json

    import httpx
    from pydantic import SecretStr

    from yrfp.collab import mailer

    seen: list[dict[str, Any]] = []
    reply: dict[str, Any] = {"code": 200, "json": [{"email": "ana@example.com", "status": "sent", "_id": "abc123"}]}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/1.0/messages/send.json"
        seen.append(json.loads(request.content))
        return httpx.Response(reply["code"], json=reply["json"])

    settings = get_settings()
    monkeypatch.setattr(settings, "mail_transport", "mandrill")
    monkeypatch.setattr(settings, "smtp_host", None)
    monkeypatch.setattr(settings, "mandrill_api_key", SecretStr("test-key-not-real"))
    monkeypatch.setattr(settings, "mandrill_subaccount", "rfp")
    assert mailer.configured(settings)
    # Every send goes through the mock HTTP transport (the after-commit e-mail task runs eagerly in tests).
    monkeypatch.setattr(
        mailer,
        "make_transport",
        lambda st: mailer.MandrillTransport(
            st, client=httpx.Client(transport=httpx.MockTransport(handler), base_url=st.mandrill_api_url + "/")
        ),
    )

    def send() -> Notification:
        return _notes(db, team["ana"])[-1]

    rid = create_rfp(as_admin, types=["DES-TMS"], title="Fictional Mandrill TMS")["rfp"]["id"]
    _assign(as_admin, _sec(as_admin, rid, "Overfill"), team["ana"], "owner")
    n = send()
    assert n.email_status == "sent" and n.email_message_id == "abc123"
    body = seen[-1]
    assert body["key"] == "test-key-not-real"
    m = body["message"]
    assert m["to"] == [{"email": "ana@example.com", "name": "Ana Writer", "type": "to"}]
    assert m["track_opens"] is False and m["track_clicks"] is False and m["tags"] == ["section_assigned"]
    assert m["subaccount"] == "rfp" and "Assigned as owner" in m["subject"] and f"/rfps/{rid}/" in m["text"]

    reply.update(code=200, json=[{"email": "ana@example.com", "status": "rejected", "reject_reason": "hard-bounce"}])
    _assign(as_admin, _sec(as_admin, rid, "Bays"), team["ana"], "owner")
    n = send()
    assert n.email_status == "failed" and n.email_error == "Mandrill rejected: hard-bounce"

    reply.update(code=500, json={"status": "error", "name": "Invalid_Key", "message": "Invalid API key"})
    _assign(as_admin, _sec(as_admin, rid, "Spares"), team["ana"], "owner")
    n = send()
    assert n.email_status == "failed" and n.email_error == "Mandrill Invalid_Key (HTTP 500)"
    assert "test-key-not-real" not in (n.email_error or "")


def test_audit_date_filter_uses_utc_days(as_admin: TestClient, seeded: Seeded, db: Session) -> None:
    """Dates in the audit filter are UTC days, whatever the server's local time zone (an event at 23:30 UTC on
    10 Jan belongs to 10 Jan, not to 11 Jan as it would in IST)."""
    at = datetime(2026, 1, 10, 23, 30, tzinfo=UTC)
    db.add(AuditEvent(tenant_id=seeded.tenant_id, action="tz.check", entity_type="test", created_at=at))
    db.commit()

    def total(**params: str) -> int:
        return int(as_admin.get("/api/v1/audit", params={"action": "tz.check", **params}).json()["total"])

    assert total(**{"from": "2026-01-10", "to": "2026-01-10"}) == 1
    assert total(**{"from": "2026-01-11"}) == 0
    assert total(to="2026-01-09") == 0
