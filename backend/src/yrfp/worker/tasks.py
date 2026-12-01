"""Worker tasks. Each task loads its ``jobs`` row, records progress and finishes it (succeeded / failed)."""

from __future__ import annotations

import uuid
from typing import Any

import structlog
from sqlalchemy import select

from yrfp.ai.client import AiError, AiUnavailable, get_ai_client
from yrfp.core.config import get_settings
from yrfp.core.db import session_factory
from yrfp.files.storage import get_storage
from yrfp.ingestion import pipeline
from yrfp.jobs import service as jobs
from yrfp.models import ExtractionRun, Job, RfpFile, RfpSummary
from yrfp.requirements import extraction
from yrfp.summary import processing
from yrfp.summary import service as summary_service
from yrfp.worker.celery_app import celery_app

log = structlog.get_logger(__name__)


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


@celery_app.task(name="yrfp.worker.tasks.ingest_rfp", bind=True, max_retries=0)  # type: ignore[untyped-decorator]
def ingest_rfp(self: object, job_id: str) -> None:
    """Process pending files, draft explainer notes and (optionally) generate the summary."""
    settings = get_settings()
    db = session_factory()()
    try:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status != "queued":
            return
        rfp_id = uuid.UUID(job.payload["rfp_id"])
        user_id = job.created_by
        jobs.mark_running(db, job)
        result: dict[str, Any] = pipeline.process_pending(db, get_storage(settings), settings, rfp_id)
        jobs.set_progress(db, job, 60)

        ai = get_ai_client(settings)
        result["explainers"] = 0
        result["summary"] = "skipped"
        if settings.ai_enabled:
            result["explainers"] = pipeline.generate_explainers(db, settings, ai, rfp_id, user_id)
            jobs.set_progress(db, job, 75)
            main_parsed = db.execute(
                select(RfpFile.id).where(
                    RfpFile.rfp_id == rfp_id,
                    RfpFile.role == "main",
                    RfpFile.parse_status == "parsed",
                    RfpFile.removed_at.is_(None),
                )
            ).first()
            if job.payload.get("summarize") and main_parsed:
                try:
                    summary_service.generate_summary(db, settings, ai, rfp_id, user_id, job.id)
                    result["summary"] = "ready"
                except (AiError, AiUnavailable) as exc:
                    result["summary"] = f"failed: {getattr(exc, 'code', 'unavailable')}"
                # First upload: extract requirements automatically (Emplay "Upload & extract"). Later uploads
                # never re-extract on their own; the user decides when to re-extract.
                if db.get(ExtractionRun, rfp_id) is None:
                    db.add(ExtractionRun(rfp_id=rfp_id, status="pending"))
                    db.commit()
                    result["extraction"] = "scheduled"
                    processing.schedule_extract(db, tenant_id=job.tenant_id, rfp_id=rfp_id, user_id=user_id)
        job = db.get(Job, uuid.UUID(job_id))
        assert job is not None
        jobs.mark_succeeded(db, job, result)
    except Exception as exc:  # noqa: BLE001 - any failure must be recorded on the job, never lost
        log.warning("ingest_failed", job_id=job_id, error_type=type(exc).__name__)
        db.rollback()
        job = db.get(Job, uuid.UUID(job_id))
        if job is not None:
            jobs.mark_failed(db, job, type(exc).__name__)
    finally:
        db.close()


@celery_app.task(name="yrfp.worker.tasks.summarize_rfp", bind=True, max_retries=0)  # type: ignore[untyped-decorator]
def summarize_rfp(self: object, job_id: str) -> None:
    settings = get_settings()
    db = session_factory()()
    try:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status != "queued":
            return
        jobs.mark_running(db, job)
        rfp_id = uuid.UUID(job.payload["rfp_id"])
        summary = summary_service.generate_summary(
            db, settings, get_ai_client(settings), rfp_id, job.created_by, job.id
        )
        job = db.get(Job, uuid.UUID(job_id))
        assert job is not None
        if summary.status == "ready":
            jobs.mark_succeeded(db, job, {"summary": "ready"})
        else:
            jobs.mark_failed(db, job, summary.error or "Summary failed")
    except Exception as exc:  # noqa: BLE001 - any failure must be recorded on the job and summary
        db.rollback()
        job = db.get(Job, uuid.UUID(job_id))
        if job is not None:
            jobs.mark_failed(db, job, getattr(exc, "detail", None) or type(exc).__name__)
        s = db.get(RfpSummary, uuid.UUID(job.payload["rfp_id"])) if job else None
        if s is not None and s.status == "running":
            s.status = "failed"
            s.error = getattr(exc, "detail", None) or "The summary could not be generated."
            db.commit()
    finally:
        db.close()


@celery_app.task(name="yrfp.worker.tasks.extract_requirements", bind=True, max_retries=0)  # type: ignore[untyped-decorator]
def extract_requirements(self: object, job_id: str) -> None:
    settings = get_settings()
    db = session_factory()()
    try:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status != "queued":
            return
        jobs.mark_running(db, job)
        rfp_id = uuid.UUID(job.payload["rfp_id"])
        file_ids = [uuid.UUID(f) for f in job.payload.get("file_ids") or []]
        run = extraction.run_extraction(
            db, settings, get_ai_client(settings), rfp_id, job.created_by, job.id, file_ids or None
        )
        job = db.get(Job, uuid.UUID(job_id))
        assert job is not None
        if run.status == "ready":
            jobs.mark_succeeded(db, job, {"extraction": "ready", **run.stats})
        else:
            jobs.mark_failed(db, job, run.error or "Extraction failed")
    except Exception as exc:  # noqa: BLE001 - any failure must be recorded on the job and the extraction run
        log.warning("extract_failed", job_id=job_id, error_type=type(exc).__name__)
        db.rollback()
        job = db.get(Job, uuid.UUID(job_id))
        if job is not None:
            jobs.mark_failed(db, job, getattr(exc, "detail", None) or type(exc).__name__)
            failed_run = db.get(ExtractionRun, uuid.UUID(job.payload["rfp_id"]))
            if failed_run is not None and failed_run.status in ("pending", "running"):
                failed_run.status = "failed"
                failed_run.error = getattr(exc, "detail", None) or "The requirements could not be extracted."
                db.commit()
    finally:
        db.close()
