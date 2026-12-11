"""Worker tasks. Each task loads its ``jobs`` row, records progress and finishes it (succeeded / failed)."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import structlog
from sqlalchemy import select

from yrfp.ai.client import AiError, AiUnavailable, get_ai_client
from yrfp.core.config import Settings, get_settings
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


@celery_app.task(name="yrfp.worker.tasks.index_library_item", bind=True, max_retries=0)  # type: ignore[untyped-decorator]
def index_library_item(self: object, job_id: str) -> None:
    """Parse, chunk, embed and auto-tag one library item (Phase 5)."""
    from yrfp.library import ingest

    settings = get_settings()
    db = session_factory()()
    try:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status != "queued":
            return
        jobs.mark_running(db, job)
        item = ingest.index_item(
            db,
            get_storage(settings),
            settings,
            get_ai_client(settings),
            uuid.UUID(job.payload["item_id"]),
            job.created_by,
            retag=bool(job.payload.get("retag", True)),
        )
        job = db.get(Job, uuid.UUID(job_id))
        assert job is not None
        if item.index_status == "indexed":
            jobs.mark_succeeded(db, job, {"chunks": item.chunk_count})
        else:
            jobs.mark_failed(db, job, item.index_error or "Indexing failed")
    except Exception as exc:  # noqa: BLE001 - recorded on the job and the item
        log.warning("library_index_failed", job_id=job_id, error_type=type(exc).__name__)
        db.rollback()
        job = db.get(Job, uuid.UUID(job_id))
        if job is not None:
            jobs.mark_failed(db, job, type(exc).__name__)
            from yrfp.models import LibraryItem

            item_row = db.get(LibraryItem, uuid.UUID(job.payload["item_id"]))
            if item_row is not None and item_row.index_status in ("pending", "processing"):
                item_row.index_status = "failed"
                item_row.index_error = (
                    f"Indexing failed (internal error: {type(exc).__name__}). "
                    "Try Re-index; if it fails again, report it."
                )
                db.commit()
    finally:
        db.close()


def _draft_one(
    db: Any,
    settings: Any,
    section_id: uuid.UUID,
    user_id: uuid.UUID,
    domains: frozenset[uuid.UUID],
    instruction: str | None,
    previous_status: str | None,
    stop: list[str] | None = None,
) -> bool:
    """Draft one section; on failure restore its status and record the reason on the section. Returns success.

    A failure that will hit every section (no AI credit, bad key, daily budget used up, gateway down) is also
    added to ``stop``, so a bulk run pauses instead of failing all its remaining sections."""
    from yrfp.drafting import service as drafting
    from yrfp.models import Section, SectionResponse

    s = db.get(Section, section_id)
    if s is None or s.deleted_at is not None:
        return False
    s.status = "generating"
    db.commit()
    try:
        drafting.draft_section(
            db,
            get_ai_client(settings),
            section_id=section_id,
            user_id=user_id,
            principal_domains=domains,
            instruction=instruction,
            previous_status=previous_status,
        )
        return True
    except Exception as exc:  # noqa: BLE001 - one failed section never stops the others; reason shown on the section
        db.rollback()
        s = db.get(Section, section_id)
        if s is not None:
            has_answer = db.execute(
                select(SectionResponse.id).where(
                    SectionResponse.section_id == s.id, SectionResponse.is_current.is_(True)
                )
            ).first()
            restore = previous_status if previous_status not in (None, "queued", "generating") else None
            s.status = restore or ("drafted" if has_answer else "failed")
            s.draft_error = (
                getattr(exc, "detail", None)
                or (str(exc) if isinstance(exc, AiUnavailable) else "")
                or type(exc).__name__
            )
            if stop is not None and (isinstance(exc, AiUnavailable) or getattr(exc, "code", None) in ACCOUNT_STOP):
                stop.append(s.draft_error)
                if s.status == "failed":
                    s.status = "pending"  # not the section's fault: Resume drafts it again
            db.commit()
        return False


@celery_app.task(name="yrfp.worker.tasks.draft_section", bind=True, max_retries=0)  # type: ignore[untyped-decorator]
def draft_section(self: object, job_id: str) -> None:
    settings = get_settings()
    db = session_factory()()
    try:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status != "queued":
            return
        jobs.mark_running(db, job)
        p = job.payload
        assert job.created_by is not None
        ok = _draft_one(
            db,
            settings,
            uuid.UUID(p["section_id"]),
            job.created_by,
            frozenset(uuid.UUID(d) for d in p["domains"]),
            p.get("instruction"),
            p.get("previous_status"),
        )
        job = db.get(Job, uuid.UUID(job_id))
        assert job is not None
        if ok:
            jobs.mark_succeeded(db, job, {"draft": "saved"})
        else:
            jobs.mark_failed(db, job, "Drafting failed")
    finally:
        db.close()


# Gateway error codes that mean every further call will fail the same way (account-wide, not the section's fault).
ACCOUNT_STOP = frozenset({"provider_no_credit", "provider_auth", "provider_permission", "gateway_unreachable"})


def _draft_group(
    settings: Settings, section_ids: list[str], user_id: uuid.UUID, domains: frozenset[uuid.UUID]
) -> list[tuple[bool, str | None]]:
    """Draft several sections at the same time, one thread and one database session per section.
    Returns (success, account-wide stop reason) per section."""

    def one(sid: str) -> tuple[bool, str | None]:
        session = session_factory()()
        stop: list[str] = []
        try:
            ok = _draft_one(session, settings, uuid.UUID(sid), user_id, domains, None, None, stop)
            return ok, (stop[0] if stop else None)
        finally:
            session.close()

    if len(section_ids) == 1:
        return [one(section_ids[0])]
    with ThreadPoolExecutor(max_workers=len(section_ids)) as pool:
        return list(pool.map(one, section_ids))


@celery_app.task(name="yrfp.worker.tasks.bulk_draft", bind=True, max_retries=0)  # type: ignore[untyped-decorator]
def bulk_draft(self: object, job_id: str) -> None:
    """Draft the run's sections in groups, re-reading the run before each group so "Pause" takes effect promptly.

    A job already "running" is a task redelivered after its worker stopped (restart, deploy, out of memory): it
    carries on with the sections not yet done instead of leaving the run stuck."""
    from yrfp.models import DraftRun, Section

    settings = get_settings()
    db = session_factory()()
    try:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status not in ("queued", "running"):
            return
        if job.status == "queued":
            jobs.mark_running(db, job)
        else:
            log.info("bulk_draft_resumed_after_worker_loss", job_id=job_id)
        run_id = uuid.UUID(job.payload["run_id"])
        domains = frozenset(uuid.UUID(d) for d in job.payload["domains"])
        user_id = job.created_by
        assert user_id is not None
        while True:
            db.expire_all()
            run = db.get(DraftRun, run_id)
            if run is None or run.status != "running":
                break
            remaining = [x for x in run.section_ids if x not in run.done_ids and x not in run.failed_ids]
            if not remaining:
                run.status = "done"
                db.commit()
                break
            # Sections are independent: draft a group at the same time (settings.ai_parallel_calls), each in its
            # own database session, then record the group; "Pause" takes effect after the group.
            group = remaining[: max(1, settings.ai_parallel_calls)]
            outcomes = _draft_group(settings, group, user_id, domains)
            db.expire_all()
            run = db.get(DraftRun, run_id)
            assert run is not None
            pairs = list(zip(group, outcomes, strict=True))
            run.done_ids = [*run.done_ids, *(sid for sid, (ok, _) in pairs if ok)]
            # A section stopped by an account-wide error is not counted as failed: it stays in the run for Resume.
            run.failed_ids = [*run.failed_ids, *(sid for sid, (ok, why) in pairs if not ok and why is None)]
            stopped = next((why for _, (_, why) in pairs if why), None)
            if stopped:
                run.status = "paused"
                for sec in db.execute(
                    select(Section).where(
                        Section.id.in_([uuid.UUID(x) for x in run.section_ids]), Section.status == "queued"
                    )
                ).scalars():
                    sec.status = "pending"
                log.warning("bulk_draft_paused", run_id=str(run_id), reason=stopped[:120])
            db.commit()
        job = db.get(Job, uuid.UUID(job_id))
        assert job is not None
        jobs.mark_succeeded(db, job, {"run": str(run_id)})
    except Exception as exc:  # noqa: BLE001 - recorded on the job
        log.warning("bulk_draft_failed", job_id=job_id, error_type=type(exc).__name__)
        db.rollback()
        job = db.get(Job, uuid.UUID(job_id))
        if job is not None:
            jobs.mark_failed(db, job, type(exc).__name__)
    finally:
        db.close()


@celery_app.task(name="yrfp.worker.tasks.assess_compliance", bind=True, max_retries=0)  # type: ignore[untyped-decorator]
def assess_compliance(self: object, job_id: str) -> None:
    """Phase 6: AI compliance assessment (advisory) of one run, in batches; failures are isolated per batch."""
    from yrfp.compliance import assess
    from yrfp.core.db import utcnow
    from yrfp.models import ComplianceRun

    settings = get_settings()
    db = session_factory()()
    try:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status != "queued":
            return
        jobs.mark_running(db, job)
        run_id = uuid.UUID(job.payload["run_id"])
        assess.run_assessment(db, get_ai_client(settings), run_id)
        job = db.get(Job, uuid.UUID(job_id))
        assert job is not None
        jobs.mark_succeeded(db, job, {"run": str(run_id)})
    except Exception as exc:  # noqa: BLE001 - recorded on the job and the run
        log.warning("compliance_assess_failed", job_id=job_id, error_type=type(exc).__name__)
        db.rollback()
        job = db.get(Job, uuid.UUID(job_id))
        if job is not None:
            run = db.get(ComplianceRun, uuid.UUID(job.payload["run_id"]))
            if run is not None and run.status == "running":
                run.status, run.error, run.finished_at = "failed", type(exc).__name__, utcnow()
            jobs.mark_failed(db, job, type(exc).__name__)
    finally:
        db.close()


@celery_app.task(name="yrfp.worker.tasks.send_notification_emails", bind=True, max_retries=0)  # type: ignore[untyped-decorator]
def send_notification_emails(self: object) -> None:
    """Phase 7: deliver pending notification e-mails (SMTP); outcome stored on each notification."""
    from yrfp.collab import mailer

    db = session_factory()()
    try:
        mailer.send_pending(db, get_settings())
    except Exception as exc:  # noqa: BLE001 - rows stay pending and go out with the next batch
        log.warning("notification_email_batch_failed", error_type=type(exc).__name__)
        db.rollback()
    finally:
        db.close()


@celery_app.task(name="yrfp.worker.tasks.send_due_reminders", bind=True, max_retries=0)  # type: ignore[untyped-decorator]
def send_due_reminders(self: object) -> dict[str, int]:
    """Phase 7 (D-072): daily due-soon / overdue reminders, run by the scheduler (Celery beat)."""
    from yrfp.collab import reminders

    db = session_factory()()
    try:
        counts = reminders.send_due_reminders(db, days=get_settings().due_reminder_days)
        log.info("due_reminders_sent", **counts)
        return counts
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@celery_app.task(name="yrfp.worker.tasks.render_export", bind=True, max_retries=0)  # type: ignore[untyped-decorator]
def render_export(self: object, job_id: str) -> None:
    """Phase 9: render one export version; failures are stored on the export (status failed, reason)."""
    from yrfp.export import service as export_service

    settings = get_settings()
    db = session_factory()()
    try:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status != "queued":
            return
        jobs.mark_running(db, job)
        exp = export_service.run_export(
            db, settings, get_storage(settings), get_ai_client(settings), uuid.UUID(job.payload["export_id"])
        )
        job = db.get(Job, uuid.UUID(job_id))
        if job is not None:
            jobs.mark_succeeded(db, job, {"status": exp.status, "pdf": exp.pdf_status})
    except Exception as exc:
        db.rollback()
        log.warning("export_failed", job_id=job_id, error_type=type(exc).__name__)
        from yrfp.models import Export

        job = db.get(Job, uuid.UUID(job_id))
        if job is not None:
            exp_row = db.get(Export, uuid.UUID(job.payload["export_id"]))
            if exp_row is not None and exp_row.status in ("queued", "rendering"):
                exp_row.status, exp_row.error = "failed", "The export could not be generated."
                if exp_row.pdf_status == "pending":
                    exp_row.pdf_status = "none"
                db.commit()
            jobs.mark_failed(db, job, type(exc).__name__)
        raise
    finally:
        db.close()


@celery_app.task(name="yrfp.worker.tasks.template_guidance", bind=True, max_retries=0)  # type: ignore[untyped-decorator]
def template_guidance(self: object, job_id: str) -> None:
    """Phase 9: AI guidance for an export template's chapters (skipped quietly when AI is off)."""
    from yrfp.export import ai as export_ai
    from yrfp.models import ExportTemplate

    settings = get_settings()
    db = session_factory()()
    try:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status != "queued":
            return
        jobs.mark_running(db, job)
        t = db.get(ExportTemplate, uuid.UUID(job.payload["template_id"]))
        updated = 0
        if t is not None and settings.ai_enabled:
            updated = export_ai.suggest_guidance(db, get_ai_client(settings), t, job.created_by)
            db.commit()
        job = db.get(Job, uuid.UUID(job_id))
        if job is not None:
            jobs.mark_succeeded(db, job, {"updated": updated})
    except Exception as exc:
        db.rollback()
        job = db.get(Job, uuid.UUID(job_id))
        if job is not None:
            jobs.mark_failed(db, job, type(exc).__name__)
        raise
    finally:
        db.close()


@celery_app.task(name="yrfp.worker.tasks.tag_master_codes", bind=True, max_retries=0)  # type: ignore[untyped-decorator]
def tag_master_codes(self: object, job_id: str) -> None:
    """Phase 12: tag an RFP's requirements with master section codes (catalogue of its proposal type)."""
    from yrfp.models import Rfp
    from yrfp.outline import catalog as outline_catalog
    from yrfp.outline import tagging

    settings = get_settings()
    db = session_factory()()
    try:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status != "queued":
            return
        jobs.mark_running(db, job)
        rfp = db.get(Rfp, uuid.UUID(job.payload["rfp_id"]))
        cat = outline_catalog.for_rfp(db, rfp) if rfp is not None else None
        if rfp is None or cat is None:
            jobs.mark_failed(db, job, "no_catalog")
            return
        counts = tagging.tag_rfp(
            db,
            get_ai_client(settings),
            rfp,
            cat,
            job.created_by,
            only_untagged=bool(job.payload.get("only_untagged")),
        )
        job = db.get(Job, uuid.UUID(job_id))
        if job is not None:
            jobs.mark_succeeded(db, job, counts)
    except Exception as exc:
        db.rollback()
        log.warning("tagging_failed", job_id=job_id, error_type=type(exc).__name__)
        job = db.get(Job, uuid.UUID(job_id))
        if job is not None:
            jobs.mark_failed(db, job, type(exc).__name__)
        raise
    finally:
        db.close()
