"""Job records shared by the API (create/read) and workers (progress/finish)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from yrfp.core.db import utcnow
from yrfp.models import Job


def create_job(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    type: str,
    payload: dict[str, Any],
    created_by: uuid.UUID | None,
    idempotency_key: str | None = None,
) -> tuple[Job, bool]:
    """Create a job, or return the existing one for the same idempotency key. Returns (job, created)."""
    if idempotency_key:
        existing = db.execute(select(Job).where(Job.idempotency_key == idempotency_key)).scalar_one_or_none()
        if existing is not None:
            return existing, False
    job = Job(tenant_id=tenant_id, type=type, payload=payload, created_by=created_by, idempotency_key=idempotency_key)
    db.add(job)
    db.flush()
    return job, True


def mark_running(db: Session, job: Job) -> None:
    job.status = "running"
    job.started_at = utcnow()
    db.commit()


def set_progress(db: Session, job: Job, progress: int) -> None:
    job.progress = max(0, min(100, progress))
    db.commit()


def mark_succeeded(db: Session, job: Job, result: dict[str, Any] | None = None) -> None:
    job.status = "succeeded"
    job.progress = 100
    job.result = result
    job.finished_at = utcnow()
    db.commit()


def mark_failed(db: Session, job: Job, error: str) -> None:
    job.status = "failed"
    job.error = error[:2000]
    job.finished_at = utcnow()
    db.commit()
