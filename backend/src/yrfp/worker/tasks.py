"""Worker tasks. Phase 1 has a diagnostic task that proves the API -> queue -> worker -> DB path."""

from __future__ import annotations

import uuid

from yrfp.core.db import session_factory
from yrfp.jobs import service as jobs
from yrfp.models import Job
from yrfp.worker.celery_app import celery_app


@celery_app.task(name="yrfp.worker.tasks.diagnostic", bind=True, max_retries=0)  # type: ignore[untyped-decorator]
def diagnostic(self: object, job_id: str) -> None:
    db = session_factory()()
    try:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status != "queued":
            return  # idempotent: a redelivered message for a finished job is ignored
        jobs.mark_running(db, job)
        jobs.set_progress(db, job, 50)
        db_ok = db.connection().exec_driver_sql("select 1").scalar() == 1
        jobs.mark_succeeded(db, job, {"database": "ok" if db_ok else "error"})
    except Exception as exc:
        db.rollback()
        job = db.get(Job, uuid.UUID(job_id))
        if job is not None:
            jobs.mark_failed(db, job, type(exc).__name__)
        raise
    finally:
        db.close()
