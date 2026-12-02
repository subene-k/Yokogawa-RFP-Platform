from __future__ import annotations

import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Header, Query, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from yrfp.auth.deps import AppSettings, CurrentPrincipal, DbSession
from yrfp.core.errors import AppError
from yrfp.core.schemas import Page
from yrfp.files.storage import get_storage
from yrfp.rfps import service
from yrfp.rfps.files import IncomingFile
from yrfp.rfps.schemas import (
    AddableFileRole,
    AssignableUser,
    FilesAddResult,
    FileUpdate,
    MemberAdd,
    OutcomeRequest,
    RfpCreate,
    RfpCreateResult,
    RfpDetail,
    RfpFileOut,
    RfpListItem,
    RfpUpdate,
    TransitionRequest,
)
from yrfp.summary import processing

router = APIRouter(prefix="/rfps", tags=["rfps"])


def _incoming(files: list[UploadFile]) -> list[IncomingFile]:
    return [IncomingFile(filename=f.filename or "file", stream=f.file) for f in files if f.filename]


def _if_match(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value.strip().strip('"'))
    except ValueError as exc:
        raise AppError("If-Match must be the record version number.", code="bad_if_match") from exc


@router.get("", response_model=Page[RfpListItem])
def list_rfps(
    principal: CurrentPrincipal,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=200)] = None,
    status: Annotated[list[str] | None, Query()] = None,
    domain: Annotated[str | None, Query(max_length=16)] = None,
    proposal_type: Annotated[str | None, Query(max_length=32, alias="proposalType")] = None,
    mine: bool = False,
    archived: bool = False,
    sort: Annotated[str, Query(max_length=20)] = "-created_at",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, alias="pageSize")] = 20,
) -> Page[RfpListItem]:
    items, total = service.list_rfps(
        db,
        principal,
        q=q,
        statuses=status or [],
        domain=domain,
        proposal_type=proposal_type,
        mine=mine,
        archived=archived,
        sort=sort,
        page=page,
        page_size=page_size,
    )
    return Page[RfpListItem](items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=RfpCreateResult, status_code=201)
def create_rfp(
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    data: Annotated[str, Form(description="JSON-encoded RfpCreate")],
    files: Annotated[list[UploadFile] | None, File()] = None,
) -> RfpCreateResult:
    try:
        body = RfpCreate.model_validate_json(data)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc
    rfp, rejected = service.create_rfp(db, principal, settings, get_storage(settings), body, _incoming(files or []))
    if rfp.files:
        # Phase 3: process the documents (and summarise them when AI is enabled) in the background.
        processing.schedule_ingest(
            db, tenant_id=principal.tenant_id, rfp_id=uuid.UUID(rfp.id), user_id=principal.user_id
        )
        rfp = service.detail(db, principal, uuid.UUID(rfp.id))
    return RfpCreateResult(rfp=rfp, rejected_files=rejected)


@router.get("/assignable-users", response_model=list[AssignableUser])
def assignable_users(
    principal: CurrentPrincipal,
    db: DbSession,
    domain: Annotated[list[str], Query(min_length=1, max_length=10, description="One or more domain codes")],
) -> list[AssignableUser]:
    return service.assignable_users(db, principal, domain)


@router.get("/{rfp_id}", response_model=RfpDetail)
def get_rfp(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> RfpDetail:
    return service.detail(db, principal, rfp_id)


@router.patch("/{rfp_id}", response_model=RfpDetail)
def update_rfp(
    rfp_id: uuid.UUID,
    body: RfpUpdate,
    principal: CurrentPrincipal,
    db: DbSession,
    if_match: Annotated[str | None, Header()] = None,
) -> RfpDetail:
    return service.update_rfp(db, principal, rfp_id, body, _if_match(if_match))


@router.post("/{rfp_id}/archive", response_model=RfpDetail)
def archive_rfp(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> RfpDetail:
    return service.set_archived(db, principal, rfp_id, True)


@router.post("/{rfp_id}/restore", response_model=RfpDetail)
def restore_rfp(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> RfpDetail:
    return service.set_archived(db, principal, rfp_id, False)


@router.post("/{rfp_id}/transition", response_model=RfpDetail)
def transition_rfp(rfp_id: uuid.UUID, body: TransitionRequest, principal: CurrentPrincipal, db: DbSession) -> RfpDetail:
    return service.transition(db, principal, rfp_id, body.to)


@router.patch("/{rfp_id}/outcome", response_model=RfpDetail)
def record_outcome(rfp_id: uuid.UUID, body: OutcomeRequest, principal: CurrentPrincipal, db: DbSession) -> RfpDetail:
    return service.record_outcome(
        db, principal, rfp_id, body.outcome, body.reason, body.reason_code, body.competitor, body.price_position
    )


@router.put("/{rfp_id}/members", response_model=RfpDetail)
def set_member(rfp_id: uuid.UUID, body: MemberAdd, principal: CurrentPrincipal, db: DbSession) -> RfpDetail:
    return service.add_member(db, principal, rfp_id, body.user_id, body.role)


@router.delete("/{rfp_id}/members/{user_id}", response_model=RfpDetail)
def remove_member(rfp_id: uuid.UUID, user_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> RfpDetail:
    return service.remove_member(db, principal, rfp_id, user_id)


@router.post("/{rfp_id}/files", response_model=FilesAddResult, status_code=201)
def add_files(
    rfp_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    files: Annotated[list[UploadFile], File()],
    role: Annotated[AddableFileRole, Form()] = "tender_file",
    include_in_extraction: Annotated[bool, Form(alias="includeInExtraction")] = False,
) -> FilesAddResult:
    stored, rejected = service.add_files(
        db, principal, settings, get_storage(settings), rfp_id, _incoming(files), role, include_in_extraction
    )
    if stored:
        processing.schedule_ingest(db, tenant_id=principal.tenant_id, rfp_id=rfp_id, user_id=principal.user_id)
    return FilesAddResult(files=stored, rejected_files=rejected)


@router.patch("/{rfp_id}/files/{file_id}", response_model=RfpFileOut)
def update_file(
    rfp_id: uuid.UUID, file_id: uuid.UUID, body: FileUpdate, principal: CurrentPrincipal, db: DbSession
) -> RfpFileOut:
    return service.update_file(db, principal, rfp_id, file_id, body.model_dump(exclude_unset=True))


@router.delete("/{rfp_id}/files/{file_id}", status_code=204)
def remove_file(rfp_id: uuid.UUID, file_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> None:
    service.remove_file(db, principal, rfp_id, file_id)


@router.get("/{rfp_id}/files/{file_id}/download")
def download_file(
    rfp_id: uuid.UUID, file_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> StreamingResponse:
    f = service.file_for_download(db, principal, rfp_id, file_id)
    storage = get_storage(settings)
    return StreamingResponse(
        storage.iter_bytes(f.storage_key),
        media_type=f.content_type,
        headers={
            # Always an attachment: tender files are never rendered inline from the API origin.
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(f.filename)}",
            "Content-Length": str(f.size_bytes),
            "X-Content-Type-Options": "nosniff",
        },
    )
