"""Summary, processing status, page source view and AI explainer endpoints (all under /rfps/{id})."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, select

from yrfp.ai.client import AiError, AiUnavailable, get_ai_client
from yrfp.ai.guard import has_enough_text
from yrfp.audit import service as audit
from yrfp.auth.deps import AppSettings, CurrentPrincipal, DbSession
from yrfp.core.errors import AppError, Conflict, NotFound
from yrfp.core.schemas import ApiModel
from yrfp.ingestion import pipeline
from yrfp.models import DocumentPage, Job, RfpFile, RfpSummary
from yrfp.rfps import access
from yrfp.summary import processing

router = APIRouter(prefix="/rfps", tags=["summary"])


class JobBrief(ApiModel):
    id: str
    type: str
    status: str
    progress: int
    error: str | None
    created_at: datetime


class ProcessingOut(ApiModel):
    files_total: int
    files_parsed: int
    files_pending: int
    files_failed: int
    latest_job: JobBrief | None


class SummaryOut(ApiModel):
    status: str  # none | pending | running | ready | failed
    ai_enabled: bool
    data: dict[str, Any] | None
    error: str | None
    model: str | None
    provider: str | None
    generated_at: datetime | None
    truncated: bool
    dropped_citations: int
    processing: ProcessingOut


class PageOut(ApiModel):
    file_id: str
    filename: str
    page_no: int
    page_count: int
    label: str | None
    source: str
    text: str


def _processing(db: DbSession, rfp_id: uuid.UUID) -> ProcessingOut:
    rows = dict(
        db.execute(
            select(RfpFile.parse_status, func.count())
            .where(RfpFile.rfp_id == rfp_id, RfpFile.removed_at.is_(None))
            .group_by(RfpFile.parse_status)
        ).all()
    )
    job = db.execute(
        select(Job).where(Job.payload["rfp_id"].astext == str(rfp_id)).order_by(Job.created_at.desc()).limit(1)
    ).scalar_one_or_none()
    return ProcessingOut(
        files_total=sum(rows.values()),
        files_parsed=rows.get("parsed", 0),
        files_pending=rows.get("pending", 0) + rows.get("processing", 0),
        files_failed=rows.get("failed", 0) + rows.get("unsupported", 0),
        latest_job=JobBrief(
            id=str(job.id),
            type=job.type,
            status=job.status,
            progress=job.progress,
            error=job.error,
            created_at=job.created_at,
        )
        if job
        else None,
    )


def _summary_out(db: DbSession, rfp_id: uuid.UUID, ai_enabled: bool) -> SummaryOut:
    s = db.get(RfpSummary, rfp_id)
    return SummaryOut(
        status=s.status if s else "none",
        ai_enabled=ai_enabled,
        data=s.data if s else None,
        error=s.error if s else None,
        model=s.model if s else None,
        provider=s.provider if s else None,
        generated_at=s.generated_at if s else None,
        truncated=s.truncated if s else False,
        dropped_citations=s.dropped_citations if s else 0,
        processing=_processing(db, rfp_id),
    )


@router.get("/{rfp_id}/summary", response_model=SummaryOut)
def get_summary(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> SummaryOut:
    access.get_visible_rfp(db, principal, rfp_id)
    return _summary_out(db, rfp_id, settings.ai_enabled)


@router.post("/{rfp_id}/summary/refresh", response_model=SummaryOut, status_code=202)
def refresh_summary(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> SummaryOut:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    if not settings.ai_enabled:
        raise AppError("AI features are switched off for this deployment.", code="ai_disabled")
    s = db.get(RfpSummary, rfp_id)
    if s is not None and s.status == "running":
        raise Conflict("A summary is already being generated.", code="summary_running")
    has_text = db.execute(
        select(RfpFile.id).where(
            RfpFile.rfp_id == rfp_id,
            RfpFile.parse_status == "parsed",
            RfpFile.include_in_extraction.is_(True),
            RfpFile.removed_at.is_(None),
        )
    ).first()
    if not has_text:
        raise Conflict("No processed tender text is available yet.", code="nothing_to_summarise")
    s = s or RfpSummary(rfp_id=rfp_id)
    s.status, s.error = "pending", None
    db.add(s)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="rfp.summary_requested",
        entity_type="rfp",
        entity_id=rfp_id,
        business_domain_id=rfp.business_domain_id,
    )
    db.commit()
    processing.schedule_summary(db, tenant_id=principal.tenant_id, rfp_id=rfp_id, user_id=principal.user_id)
    return _summary_out(db, rfp_id, settings.ai_enabled)


@router.post("/{rfp_id}/reprocess", response_model=ProcessingOut, status_code=202)
def reprocess(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> ProcessingOut:
    """Re-run document processing for every file (e.g. after a converter/OCR upgrade). Pages are replaced."""
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    files = db.execute(select(RfpFile).where(RfpFile.rfp_id == rfp_id, RfpFile.removed_at.is_(None))).scalars().all()
    for f in files:
        if f.parent_file_id is not None:
            f.removed_at = f.removed_at or f.created_at  # children are recreated by unpacking their parent again
            continue
        f.parse_status = "pending"
        f.flags = {k: v for k, v in (f.flags or {}).items() if k == "depth"}
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="rfp.reprocess",
        entity_type="rfp",
        entity_id=rfp_id,
        business_domain_id=rfp.business_domain_id,
    )
    db.commit()
    processing.schedule_ingest(
        db, tenant_id=principal.tenant_id, rfp_id=rfp_id, user_id=principal.user_id, summarize=False
    )
    return _processing(db, rfp_id)


@router.get("/{rfp_id}/files/{file_id}/pages/{page_no}", response_model=PageOut)
def get_page(
    rfp_id: uuid.UUID, file_id: uuid.UUID, page_no: int, principal: CurrentPrincipal, db: DbSession
) -> PageOut:
    """Source text of one page, so users can check every AI citation against the tender."""
    access.get_visible_rfp(db, principal, rfp_id)
    f = db.get(RfpFile, file_id)
    if f is None or f.rfp_id != rfp_id or f.removed_at is not None:
        raise NotFound()
    page = db.execute(
        select(DocumentPage).where(DocumentPage.file_id == file_id, DocumentPage.page_no == page_no)
    ).scalar_one_or_none()
    if page is None:
        raise NotFound()
    return PageOut(
        file_id=str(f.id),
        filename=f.filename,
        page_no=page.page_no,
        page_count=f.page_count or 0,
        label=page.label,
        source=page.source,
        text=page.text,
    )


@router.post("/{rfp_id}/files/{file_id}/explainer/suggest", response_model=dict[str, Any])
def suggest_explainer(
    rfp_id: uuid.UUID, file_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    access.require_manage(principal, rfp)
    f = db.get(RfpFile, file_id)
    if f is None or f.rfp_id != rfp_id or f.removed_at is not None:
        raise NotFound()
    if f.parse_status != "parsed" or not f.text_chars:
        raise Conflict("This file has no processed text yet.", code="not_processed")
    texts = db.execute(select(DocumentPage.text).where(DocumentPage.file_id == file_id)).scalars().all()
    if not has_enough_text(*(t or "" for t in texts)):
        raise Conflict(
            "This file has too little readable text for an AI description. Please describe it yourself.",
            code="insufficient_text",
        )
    try:
        done = pipeline.generate_explainers(db, settings, get_ai_client(settings), rfp_id, principal.user_id, [file_id])
    except AiUnavailable as exc:
        raise AppError("AI features are switched off for this deployment.", code="ai_disabled") from exc
    except AiError as exc:
        raise AppError(exc.detail, code=exc.code) from exc
    db.refresh(f)
    if not done:
        raise AppError("No explainer could be generated.", code="explainer_failed")
    return {"explainer": f.explainer, "explainerSource": f.explainer_source}
