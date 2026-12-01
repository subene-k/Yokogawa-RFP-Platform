from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import structlog
from fastapi import APIRouter, Depends

from yrfp.audit import service as audit
from yrfp.auth.deps import CurrentPrincipal, DbSession, require_permission
from yrfp.core.errors import NotFound
from yrfp.core.schemas import ApiModel
from yrfp.jobs import service as jobs
from yrfp.models import Job

router = APIRouter(tags=["jobs"])
log = structlog.get_logger(__name__)


class JobOut(ApiModel):
    id: str
    type: str
    status: str
    progress: int
    result: dict[str, Any] | None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


def _out(job: Job) -> JobOut:
    return JobOut(
        id=str(job.id),
        type=job.type,
        status=job.status,
        progress=job.progress,
        result=job.result,
        error=job.error,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> JobOut:
    job = db.get(Job, job_id)
    # Users may read their own jobs; admins (manage_settings) may read any job in the tenant.
    if (
        job is None
        or job.tenant_id != principal.tenant_id
        or (job.created_by != principal.user_id and not principal.can("manage_settings"))
    ):
        raise NotFound()
    return _out(job)


@router.post(
    "/system/diagnostic-job",
    response_model=JobOut,
    status_code=202,
    dependencies=[Depends(require_permission("manage_settings"))],
)
def start_diagnostic_job(principal: CurrentPrincipal, db: DbSession) -> JobOut:
    """Admin diagnostic: enqueue a job that the worker completes, proving the queue path works."""
    from yrfp.worker.tasks import diagnostic  # local import keeps Celery optional for API-only processes

    job, _ = jobs.create_job(
        db, tenant_id=principal.tenant_id, type="diagnostic", payload={}, created_by=principal.user_id
    )
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="job.create",
        entity_type="job",
        entity_id=job.id,
        after={"type": "diagnostic"},
    )
    db.commit()
    try:
        diagnostic.delay(str(job.id))
    except Exception as exc:  # noqa: BLE001 - broker unavailable: fail the job visibly, not silently
        log.warning("enqueue_failed", job_id=str(job.id), error_type=type(exc).__name__)
        jobs.mark_failed(db, job, "Queue unavailable")
    db.refresh(job)
    return _out(job)
