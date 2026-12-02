"""Notification e-mail (worker). Plain text, a link back to the platform, no answer or document content.

Delivery is skipped (``email_status = skipped``) when SMTP is not configured or the tenant switched notification
e-mails off; failures are recorded per notification (``failed`` + short reason) and never block the in-app message.
"""

from __future__ import annotations

import contextlib
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from yrfp.core.config import Settings
from yrfp.core.db import utcnow
from yrfp.models import Notification, TenantSettings, User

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
    lines += ["", f"Open: {link}", "", f"You receive this because you work on this RFP in {brand}."]
    msg.set_content("\n".join(lines))
    return msg


def _smtp(settings: Settings) -> smtplib.SMTP:
    assert settings.smtp_host
    smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
    if settings.smtp_starttls:
        smtp.starttls(context=ssl.create_default_context())
    if settings.smtp_username and settings.smtp_password:
        smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
    return smtp


def send_pending(db: Session, settings: Settings) -> dict[str, int]:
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
    smtp: smtplib.SMTP | None = None
    try:
        for n, user in rows:
            if n.tenant_id not in tenants:
                tenants[n.tenant_id] = db.get(TenantSettings, n.tenant_id)
            ts = tenants[n.tenant_id]
            if not settings.smtp_host or (ts is not None and not ts.notifications_enabled) or not user.is_active:
                n.email_status = "skipped"
                counts["skipped"] += 1
                continue
            try:
                if smtp is None:
                    smtp = _smtp(settings)
                smtp.send_message(build_message(n, user, settings, ts))
                n.email_status, n.emailed_at, n.email_error = "sent", utcnow(), None
                counts["sent"] += 1
            except (smtplib.SMTPException, OSError) as exc:
                n.email_status, n.email_error = "failed", type(exc).__name__
                counts["failed"] += 1
                log.warning("notification_email_failed", error_type=type(exc).__name__)
                smtp = None
    finally:
        if smtp is not None:
            with contextlib.suppress(smtplib.SMTPException, OSError):
                smtp.quit()
        db.commit()
    return counts
