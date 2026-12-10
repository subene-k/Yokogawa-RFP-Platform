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


LIBRARY_BULK_QUEUE = "library-bulk"


def _enqueue(db: Session, job: Job, task_name: str, queue: str | None = None) -> Job:
    from yrfp.worker import tasks  # local import: Celery is only needed when a job is scheduled

    task = getattr(tasks, task_name)
    try:
        if queue:
            task.apply_async(args=[str(job.id)], queue=queue)
        else:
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


LIBRARY_INDEX = "library_index"


def schedule_library_index(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    item_id: uuid.UUID,
    user_id: uuid.UUID | None,
    retag: bool = True,
    bulk: bool = False,
) -> Job:
    """Bulk loads go to a separate lower-priority queue: the library worker serves both queues in turn, so a single
    upload from the browser is never stuck behind thousands of bulk-loaded files."""
    job, _ = jobs.create_job(
        db,
        tenant_id=tenant_id,
        type=LIBRARY_INDEX,
        created_by=user_id,
        payload={"item_id": str(item_id), "retag": retag},
    )
    db.commit()
    return _enqueue(db, job, "index_library_item", LIBRARY_BULK_QUEUE if bulk else None)


SECTION_DRAFT = "section_draft"
BULK_DRAFT = "bulk_draft"


def schedule_section_draft(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    section_id: uuid.UUID,
    user_id: uuid.UUID,
    domains: list[str],
    instruction: str | None,
    previous_status: str | None,
) -> Job:
    job, _ = jobs.create_job(
        db,
        tenant_id=tenant_id,
        type=SECTION_DRAFT,
        created_by=user_id,
        payload={
            "section_id": str(section_id),
            "domains": domains,
            "instruction": instruction,
            "previous_status": previous_status,
        },
    )
    db.commit()
    return _enqueue(db, job, "draft_section")


def schedule_bulk_draft(
    db: Session, *, tenant_id: uuid.UUID, run_id: uuid.UUID, user_id: uuid.UUID, domains: list[str]
) -> Job:
    job, _ = jobs.create_job(
        db,
        tenant_id=tenant_id,
        type=BULK_DRAFT,
        created_by=user_id,
        payload={"run_id": str(run_id), "domains": domains},
    )
    db.commit()
    return _enqueue(db, job, "bulk_draft")


COMPLIANCE_ASSESS = "compliance_assess"


def schedule_compliance(db: Session, *, tenant_id: uuid.UUID, run_id: uuid.UUID, user_id: uuid.UUID) -> Job:
    """Phase 6: AI compliance assessment of a run's requirements (default queue, like drafting)."""
    job, _ = jobs.create_job(
        db,
        tenant_id=tenant_id,
        type=COMPLIANCE_ASSESS,
        created_by=user_id,
        payload={"run_id": str(run_id)},
    )
    db.commit()
    return _enqueue(db, job, "assess_compliance")


EXPORT_RENDER = "export_render"
TEMPLATE_GUIDANCE = "template_guidance"


def schedule_export(db: Session, *, tenant_id: uuid.UUID, export_id: uuid.UUID, user_id: uuid.UUID) -> Job:
    """Phase 9: render an export version (DOCX + PDF, or the filled Excel questionnaire) on the default queue."""
    job, _ = jobs.create_job(
        db, tenant_id=tenant_id, type=EXPORT_RENDER, created_by=user_id, payload={"export_id": str(export_id)}
    )
    db.commit()
    return _enqueue(db, job, "render_export")


def schedule_template_guidance(db: Session, *, tenant_id: uuid.UUID, template_id: uuid.UUID, user_id: uuid.UUID) -> Job:
    """Phase 9: AI guidance lines for a newly analysed export template (light tier, optional)."""
    job, _ = jobs.create_job(
        db, tenant_id=tenant_id, type=TEMPLATE_GUIDANCE, created_by=user_id, payload={"template_id": str(template_id)}
    )
    db.commit()
    return _enqueue(db, job, "template_guidance")


OUTLINE_TAG = "outline_tag"


def schedule_tagging(
    db: Session, *, tenant_id: uuid.UUID, rfp_id: uuid.UUID, user_id: uuid.UUID, only_untagged: bool = False
) -> Job:
    """Phase 12: master-code tagging of an RFP's requirements (Opus, default queue)."""
    job, _ = jobs.create_job(
        db,
        tenant_id=tenant_id,
        type=OUTLINE_TAG,
        created_by=user_id,
        payload={"rfp_id": str(rfp_id), "only_untagged": only_untagged},
    )
    db.commit()
    return _enqueue(db, job, "tag_master_codes")
