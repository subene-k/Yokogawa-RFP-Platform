"""Requirements tab and section detail API (Phase 4). Permission rules: see ``requirements.service``."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Header, Query, Response
from sqlalchemy import select

from yrfp.audit import service as audit
from yrfp.auth.deps import AppSettings, CurrentPrincipal, DbSession
from yrfp.core.errors import AppError, Conflict
from yrfp.models import ExtractionRun, RfpFile
from yrfp.requirements import service
from yrfp.requirements.schemas import (
    ActivityOut,
    AssignIn,
    BulkAssignIn,
    BulkResult,
    CommentIn,
    CommentOut,
    ExtractIn,
    ExtractionOut,
    FindingOut,
    Preset,
    ResponseIn,
    RestoreIn,
    ReviewIn,
    SectionCreate,
    SectionDetail,
    SectionItem,
    SectionList,
    SectionUpdate,
    TargetDateIn,
)
from yrfp.rfps import access
from yrfp.rfps.router import _if_match
from yrfp.summary import processing

rfp_router = APIRouter(prefix="/rfps", tags=["requirements"])
section_router = APIRouter(prefix="/sections", tags=["requirements"])


# ---------------------------------------------------------------------------------------------- RFP level


@rfp_router.get("/{rfp_id}/sections", response_model=SectionList)
def list_sections(
    rfp_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    preset: Preset = "all",
    type: Annotated[list[str] | None, Query(description="Node role(s)")] = None,
    status: Annotated[list[str] | None, Query()] = None,
    section_type: Annotated[list[str] | None, Query(alias="sectionType")] = None,
    assignee: Annotated[str | None, Query(description="User id, 'me' or 'none'")] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> SectionList:
    return service.list_sections(
        db,
        principal,
        rfp_id,
        settings.ai_enabled,
        preset=preset,
        node_role=type,
        status=status,
        assignee=assignee,
        section_type=section_type,
        q=q,
    )


@rfp_router.post("/{rfp_id}/sections", response_model=SectionItem, status_code=201)
def create_section(rfp_id: uuid.UUID, body: SectionCreate, principal: CurrentPrincipal, db: DbSession) -> SectionItem:
    return service.create_section(db, principal, rfp_id, body)


@rfp_router.post("/{rfp_id}/sections/bulk-assign", response_model=BulkResult)
def bulk_assign(rfp_id: uuid.UUID, body: BulkAssignIn, principal: CurrentPrincipal, db: DbSession) -> BulkResult:
    return BulkResult(updated=service.bulk_assign(db, principal, rfp_id, body))


@rfp_router.get("/{rfp_id}/extraction", response_model=ExtractionOut)
def get_extraction(
    rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> ExtractionOut:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    return service.extraction_out(db, principal, rfp, settings.ai_enabled)


@rfp_router.post("/{rfp_id}/extract", response_model=ExtractionOut, status_code=202)
def extract(
    rfp_id: uuid.UUID, body: ExtractIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> ExtractionOut:
    """(Re-)extract requirements. Re-extraction upserts by clause, so answers are kept and nothing is duplicated."""
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    if not settings.ai_enabled:
        raise AppError("AI features are switched off for this deployment.", code="ai_disabled")
    run = db.get(ExtractionRun, rfp_id)
    if run is not None and run.status in ("pending", "running"):
        raise Conflict("Requirements are already being extracted.", code="extraction_running")
    file_ids = [service._uuid(f, "file") for f in body.file_ids]
    has_text = db.execute(
        select(RfpFile.id).where(
            RfpFile.rfp_id == rfp_id,
            RfpFile.parse_status == "parsed",
            RfpFile.include_in_extraction.is_(True),
            RfpFile.removed_at.is_(None),
            RfpFile.superseded_at.is_(None),
            *([RfpFile.id.in_(file_ids)] if file_ids else []),
        )
    ).first()
    if not has_text:
        raise Conflict("No processed tender text is available yet.", code="nothing_to_extract")
    run = run or ExtractionRun(rfp_id=rfp_id)
    run.status, run.error = "pending", None
    db.add(run)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="rfp.extraction_requested",
        entity_type="rfp",
        entity_id=rfp_id,
        business_domain_id=rfp.business_domain_id,
        after={"files": [str(f) for f in file_ids]},
    )
    db.commit()
    processing.schedule_extract(
        db, tenant_id=principal.tenant_id, rfp_id=rfp_id, user_id=principal.user_id, file_ids=file_ids
    )
    db.expire_all()
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    return service.extraction_out(db, principal, rfp, settings.ai_enabled)


@rfp_router.get("/{rfp_id}/extract-completeness", response_model=list[FindingOut])
def completeness(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> list[FindingOut]:
    return service.list_findings(db, principal, rfp_id)


@rfp_router.post("/{rfp_id}/findings/{finding_id}/dismiss", status_code=204)
def dismiss_finding(rfp_id: uuid.UUID, finding_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> Response:
    service.dismiss_finding(db, principal, rfp_id, finding_id)
    return Response(status_code=204)


@rfp_router.post("/{rfp_id}/findings/{finding_id}/add", response_model=SectionItem, status_code=201)
def add_finding(rfp_id: uuid.UUID, finding_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> SectionItem:
    return service.add_finding(db, principal, rfp_id, finding_id)


@rfp_router.post("/{rfp_id}/sections/snapshot/{snapshot_id}/restore", response_model=BulkResult)
def restore_snapshot(
    rfp_id: uuid.UUID, snapshot_id: uuid.UUID, body: RestoreIn, principal: CurrentPrincipal, db: DbSession
) -> BulkResult:
    return BulkResult(updated=service.restore_snapshot(db, principal, rfp_id, snapshot_id, body.section_ids))


@rfp_router.post("/{rfp_id}/sections/snapshot/{snapshot_id}/dismiss", status_code=204)
def dismiss_snapshot(rfp_id: uuid.UUID, snapshot_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> Response:
    service.dismiss_snapshot(db, principal, rfp_id, snapshot_id)
    return Response(status_code=204)


# ---------------------------------------------------------------------------------------------- section level


@section_router.get("/{section_id}", response_model=SectionDetail)
def get_section(
    section_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> SectionDetail:
    d = service.section_detail(db, principal, section_id)
    d.ai_enabled = settings.ai_enabled
    return d


@section_router.patch("/{section_id}", response_model=SectionItem)
def update_section(
    section_id: uuid.UUID,
    body: SectionUpdate,
    principal: CurrentPrincipal,
    db: DbSession,
    if_match: Annotated[str | None, Header()] = None,
) -> SectionItem:
    return service.update_section(db, principal, section_id, body, _if_match(if_match))


@section_router.delete("/{section_id}", status_code=204)
def delete_section(section_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> Response:
    service.delete_section(db, principal, section_id)
    return Response(status_code=204)


@section_router.put("/{section_id}/target-date", response_model=SectionItem)
def set_target_date(
    section_id: uuid.UUID, body: TargetDateIn, principal: CurrentPrincipal, db: DbSession
) -> SectionItem:
    return service.set_target_date(db, principal, section_id, body.target_date)


@section_router.post("/{section_id}/assignees", response_model=SectionItem)
def add_assignee(section_id: uuid.UUID, body: AssignIn, principal: CurrentPrincipal, db: DbSession) -> SectionItem:
    return service.add_assignee(db, principal, section_id, body.user_id, body.role)


@section_router.delete("/{section_id}/assignees/{user_id}", response_model=SectionItem)
def remove_assignee(
    section_id: uuid.UUID,
    user_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    role: Annotated[str, Query(pattern="^(owner|contributor|reviewer)$")],
) -> SectionItem:
    return service.remove_assignee(db, principal, section_id, user_id, role)


@section_router.get("/{section_id}/audit", response_model=list[ActivityOut])
def section_activity(section_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> list[ActivityOut]:
    return service.activity(db, principal, section_id)


@section_router.post("/{section_id}/responses", response_model=SectionDetail, status_code=201)
def add_response(section_id: uuid.UUID, body: ResponseIn, principal: CurrentPrincipal, db: DbSession) -> SectionDetail:
    return service.add_response(db, principal, section_id, body)


@section_router.post("/{section_id}/responses/{response_id}/promote", response_model=SectionDetail)
def promote_response(
    section_id: uuid.UUID, response_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> SectionDetail:
    return service.promote_response(db, principal, section_id, response_id)


@section_router.post("/{section_id}/submit", response_model=SectionDetail)
def submit(section_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> SectionDetail:
    return service.submit(db, principal, section_id)


@section_router.post("/{section_id}/approve", response_model=SectionDetail)
def approve(section_id: uuid.UUID, body: ReviewIn, principal: CurrentPrincipal, db: DbSession) -> SectionDetail:
    return service.approve(db, principal, section_id, body.comment)


@section_router.post("/{section_id}/request-changes", response_model=SectionDetail)
def request_changes(section_id: uuid.UUID, body: ReviewIn, principal: CurrentPrincipal, db: DbSession) -> SectionDetail:
    return service.request_changes(db, principal, section_id, body.comment)


@section_router.post("/{section_id}/confirm", response_model=SectionDetail)
def confirm(section_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> SectionDetail:
    return service.confirm(db, principal, section_id)


@section_router.post("/{section_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(section_id: uuid.UUID, body: CommentIn, principal: CurrentPrincipal, db: DbSession) -> CommentOut:
    return service.add_comment(db, principal, section_id, body)


@section_router.post("/{section_id}/comments/{comment_id}/resolve", response_model=CommentOut)
def resolve_comment(
    section_id: uuid.UUID, comment_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> CommentOut:
    return service.resolve_comment(db, principal, section_id, comment_id)
