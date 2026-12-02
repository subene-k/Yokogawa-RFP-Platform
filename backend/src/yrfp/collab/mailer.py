"""Notification e-mail (worker). Plain text, a link back to the platform, no answer or document content.

Transports: SMTP (dev, Mailpit) or Mandrill's HTTP API (production, D-073). Delivery is skipped
(``email_status = skipped``) when no transport is configured, the tenant switched notification e-mails off, or the
user opted out of that kind (``email_error = user_opt_out``, D-071); failures are recorded per notification
(``failed`` + short reason) and never block the in-app message.
"""

from __future__ import annotations

import contextlib
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from typing import Any, Protocol

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from yrfp.core.config import Settings
from yrfp.core.db import utcnow
from yrfp.models import Notification, NotificationPreference, TenantSettings, User

log = structlog.get_logger(__name__)

BATCH = 200


def build_message(n: Notification, user: User, settings: Settings, ts: TenantSettings | None) -> EmailMessage:
    brand = (ts.brand_name if ts and ts.brand_name else None) or "RFP Platform"
    sender_name = (ts.sender_name if ts and ts.sender_name else None) or brand
    sender = (ts.sender_address if ts and ts.sender_address else None) or settings.mail_from
    msg = EmailMessage()
    msg["Subject"] = f"[{brand}] {n.title}"
    msg["From"] = formataddr((sender_name, sender))
    msg["To"] = formataddr((user.display_name, user.email))
    link = f"{settings.public_base_url.rstrip('/')}{n.link or ''}"
    lines = [f"Hello {user.display_name},", "", n.title]
    if n.body:
        lines += ["", n.body]
    lines += [
        "",
        f"Open: {link}",
        "",
        f"You receive this because you work on this RFP in {brand}.",
        "You can change which e-mails you get under Notifications > E-mail settings.",
    ]
    msg.set_content("\n".join(lines))
    return msg


class MailError(Exception):
    """A send that failed; ``reason`` is short and safe to store (no content, no credentials)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason[:300]


class Transport(Protocol):
    def send(self, msg: EmailMessage, *, tag: str) -> str | None: ...  # provider message id, if any

    def close(self) -> None: ...


class SmtpTransport:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._smtp: smtplib.SMTP | None = None

    def _connect(self) -> smtplib.SMTP:
        s = self.settings
        assert s.smtp_host
        smtp = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20)
        if s.smtp_starttls:
            smtp.starttls(context=ssl.create_default_context())
        if s.smtp_username and s.smtp_password:
            smtp.login(s.smtp_username, s.smtp_password.get_secret_value())
        return smtp

    def send(self, msg: EmailMessage, *, tag: str) -> str | None:
        try:
            if self._smtp is None:
                self._smtp = self._connect()
            self._smtp.send_message(msg)
        except (smtplib.SMTPException, OSError) as exc:
            self._smtp = None  # reconnect for the next message
            raise MailError(type(exc).__name__) from exc
        return None

    def close(self) -> None:
        if self._smtp is not None:
            with contextlib.suppress(smtplib.SMTPException, OSError):
                self._smtp.quit()
            self._smtp = None


class MandrillTransport:
    """Mandrill (Mailchimp Transactional) HTTP API, ``messages/send`` (D-073).

    Open and click tracking are off: the e-mail only carries a link into the platform, and tracking would rewrite
    that link and record reading behaviour. The API key never leaves this process and is never logged.
    """

    ACCEPTED = frozenset({"sent", "queued", "scheduled"})

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        assert settings.mandrill_api_key
        self.settings = settings
        self._key = settings.mandrill_api_key.get_secret_value()
        self._http = client or httpx.Client(base_url=settings.mandrill_api_url.rstrip("/") + "/", timeout=20.0)

    def payload(self, msg: EmailMessage, *, tag: str) -> dict[str, Any]:
        from_name, from_email = parseaddr(str(msg["From"]))
        to_name, to_email = parseaddr(str(msg["To"]))
        body = msg.get_body(("plain",))
        message: dict[str, Any] = {
            "subject": str(msg["Subject"]),
            "text": body.get_content() if body is not None else "",
            "from_email": from_email,
            "from_name": from_name,
            "to": [{"email": to_email, "name": to_name, "type": "to"}],
            "track_opens": False,
            "track_clicks": False,
            "auto_html": False,
            "preserve_recipients": False,
            "tags": [tag[:50]],
        }
        if self.settings.mandrill_subaccount:
            message["subaccount"] = self.settings.mandrill_subaccount
        return {"key": self._key, "message": message}

    def send(self, msg: EmailMessage, *, tag: str) -> str | None:
        try:
            r = self._http.post("messages/send.json", json=self.payload(msg, tag=tag))
        except httpx.HTTPError as exc:
            raise MailError(type(exc).__name__) from exc
        try:
            data = r.json()
        except ValueError as exc:
            raise MailError(f"HTTP {r.status_code}") from exc
        if r.status_code != 200 or not isinstance(data, list) or not data:
            name = data.get("name") if isinstance(data, dict) else None
            raise MailError(f"Mandrill {name or 'error'} (HTTP {r.status_code})")
        first = data[0] if isinstance(data[0], dict) else {}
        status = str(first.get("status") or "")
        if status not in self.ACCEPTED:
            raise MailError(f"Mandrill {status or 'unknown'}: {first.get('reject_reason') or 'no reason given'}")
        mid = first.get("_id")
        return str(mid)[:100] if mid else None

    def close(self) -> None:
        self._http.close()


def configured(settings: Settings) -> bool:
    if settings.mail_transport == "mandrill":
        return settings.mandrill_api_key is not None and bool(settings.mandrill_api_key.get_secret_value())
    return bool(settings.smtp_host)


def make_transport(settings: Settings) -> Transport:
    return MandrillTransport(settings) if settings.mail_transport == "mandrill" else SmtpTransport(settings)


def opted_out(pref: NotificationPreference | None, kind: str) -> bool:
    if pref is None:
        return False
    return (not pref.email_enabled) or kind in (pref.email_kinds_off or [])


def send_pending(db: Session, settings: Settings, transport: Transport | None = None) -> dict[str, int]:
    """Send every pending notification e-mail (oldest first). Returns counts per outcome."""
    rows = list(
        db.execute(
            select(Notification, User)
            .join(User, User.id == Notification.user_id)
            .where(Notification.email_status == "pending")
            .order_by(Notification.created_at)
            .limit(BATCH)
            .with_for_update(of=Notification, skip_locked=True)
        ).all()
    )
    counts = {"sent": 0, "skipped": 0, "failed": 0}
    if not rows:
        return counts
    tenants: dict[object, TenantSettings | None] = {}
    prefs = {
        p.user_id: p
        for p in db.execute(
            select(NotificationPreference).where(NotificationPreference.user_id.in_({u.id for _, u in rows}))
        ).scalars()
    }
    enabled = configured(settings)
    try:
        for n, user in rows:
            if n.tenant_id not in tenants:
                tenants[n.tenant_id] = db.get(TenantSettings, n.tenant_id)
            ts = tenants[n.tenant_id]
            if not enabled or (ts is not None and not ts.notifications_enabled) or not user.is_active:
                n.email_status = "skipped"
                counts["skipped"] += 1
                continue
            if opted_out(prefs.get(user.id), n.kind):
                n.email_status, n.email_error = "skipped", "user_opt_out"
                counts["skipped"] += 1
                continue
            try:
                if transport is None:
                    transport = make_transport(settings)
                mid = transport.send(build_message(n, user, settings, ts), tag=n.kind)
                n.email_status, n.emailed_at, n.email_error, n.email_message_id = "sent", utcnow(), None, mid
                counts["sent"] += 1
            except MailError as exc:
                n.email_status, n.email_error = "failed", exc.reason
                counts["failed"] += 1
                log.warning("notification_email_failed", reason=exc.reason)
    finally:
        if transport is not None:
            transport.close()
        db.commit()
    return counts
