"""Scheduling of document-processing and summary jobs (called by the API after uploads and on refresh)."""

from __future__ import annotations

import uuid

import structlog
from sqlalchemy.orm import Session

from yrfp.jobs import service as jobs
from yrfp.models import Job

log = structlog.get_logger(__name__)

INGEST = "rfp_ingest"
SUMMARY = "rfp_summary"
EXTRACT = "rfp_extract"


def _enqueue(db: Session, job: Job, task_name: str) -> Job:
    from yrfp.worker import tasks  # local import: Celery is only needed when a job is scheduled

    task = getattr(tasks, task_name)
    try:
        task.delay(str(job.id))
    except Exception as exc:  # noqa: BLE001 - broker down: fail visibly, never silently drop work
        log.warning("enqueue_failed", job_id=str(job.id), error_type=type(exc).__name__)
        db.rollback()
        fresh = db.get(Job, job.id)
        if fresh is not None and fresh.status == "queued":
            jobs.mark_failed(db, fresh, "Queue unavailable")
    db.expire_all()
    return db.get(Job, job.id) or job


def schedule_ingest(
    db: Session, *, tenant_id: uuid.UUID, rfp_id: uuid.UUID, user_id: uuid.UUID | None, summarize: bool = True
) -> Job:
    job, _ = jobs.create_job(
        db,
        tenant_id=tenant_id,
        type=INGEST,
        created_by=user_id,
        payload={"rfp_id": str(rfp_id), "summarize": summarize},
    )
    db.commit()
    return _enqueue(db, job, "ingest_rfp")


def schedule_summary(db: Session, *, tenant_id: uuid.UUID, rfp_id: uuid.UUID, user_id: uuid.UUID | None) -> Job:
    job, _ = jobs.create_job(db, tenant_id=tenant_id, type=SUMMARY, created_by=user_id, payload={"rfp_id": str(rfp_id)})
    db.commit()
    return _enqueue(db, job, "summarize_rfp")


def schedule_extract(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    rfp_id: uuid.UUID,
    user_id: uuid.UUID | None,
    file_ids: list[uuid.UUID] | None = None,
) -> Job:
    job, _ = jobs.create_job(
        db,
        tenant_id=tenant_id,
        type=EXTRACT,
        created_by=user_id,
        payload={"rfp_id": str(rfp_id), "file_ids": [str(f) for f in file_ids or []]},
    )
    db.commit()
    return _enqueue(db, job, "extract_requirements")
