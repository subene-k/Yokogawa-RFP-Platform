"""Content Library API (Phase 5). Permission rules: see ``library.service``."""

from __future__ import annotations

import json
import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Header, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import Field, ValidationError

from yrfp.ai.client import AiError, AiUnavailable, EmbedRequest, get_ai_client
from yrfp.auth.deps import AppSettings, CurrentPrincipal, DbSession
from yrfp.core.errors import AppError, Conflict, Forbidden, NotFound
from yrfp.core.schemas import ApiModel, Page
from yrfp.files.storage import get_storage
from yrfp.library import search as lib_search
from yrfp.library import service
from yrfp.library.schemas import (
    DimensionOut,
    FolderOut,
    GuidelineIn,
    GuidelineOut,
    ItemUpdate,
    LibraryItemDetail,
    LibraryItemOut,
    LibraryPageOut,
    SearchHit,
    SearchIn,
    ShareIn,
    TagValueIn,
    TagValueUpdate,
    UploadResult,
)
from yrfp.models import BusinessDomain
from yrfp.rfps.files import IncomingFile
from yrfp.rfps.router import _if_match
from yrfp.summary import processing

router = APIRouter(prefix="/library", tags=["library"])


class UploadMeta(ApiModel):
    domain: str
    proposal_types: list[str] = Field(default_factory=list)
    folder: str | None = None
    notes: str | None = None
    approve: bool = False
    relative_paths: list[str] | None = None
    # Bulk loads (import script) are indexed on the lower-priority queue; only affects ordering, not access.
    bulk: bool = False


@router.get("/items", response_model=Page[LibraryItemOut])
def list_items(
    principal: CurrentPrincipal,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=200)] = None,
    domain: str | None = None,
    approval: str | None = None,
    tag: str | None = None,
    proposal_type: Annotated[str | None, Query(alias="proposalType")] = None,
    folder: str | None = None,
    include_archived: Annotated[bool, Query(alias="includeArchived")] = False,
    include_old_versions: Annotated[bool, Query(alias="includeOldVersions")] = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=200)] = 50,
) -> Page[LibraryItemOut]:
    return service.list_items(
        db,
        principal,
        q=q,
        domain=domain,
        approval=approval,
        tag=tag,
        proposal_type=proposal_type,
        folder=folder,
        include_archived=include_archived,
        include_old_versions=include_old_versions,
        page=page,
        page_size=page_size,
    )


@router.get("/folders", response_model=list[FolderOut])
def list_folders(principal: CurrentPrincipal, db: DbSession, domain: str | None = None) -> list[FolderOut]:
    """Folder tree of the visible library (for browsing large bulk loads)."""
    return service.folders(db, principal, domain)


@router.post("/items", response_model=UploadResult, status_code=201)
def upload(
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    data: Annotated[str, Form(description="JSON: domain, proposalTypes, folder, notes, approve, relativePaths")],
    files: Annotated[list[UploadFile], File()],
) -> UploadResult:
    try:
        meta = UploadMeta.model_validate(json.loads(data))
    except (ValueError, ValidationError) as exc:
        raise AppError("Invalid upload details.", code="invalid_upload") from exc
    if len(files) > 200:
        raise AppError("Upload at most 200 files at a time.", code="too_many_files")
    result, ids = service.upload(
        db,
        get_storage(settings),
        settings,
        principal,
        [IncomingFile(f.filename or "file", f.file) for f in files],
        domain_code=meta.domain,
        proposal_types=meta.proposal_types,
        folder=meta.folder,
        notes=meta.notes,
        approve=meta.approve,
        relative_paths=meta.relative_paths,
    )
    for item_id in ids:
        processing.schedule_library_index(
            db, tenant_id=principal.tenant_id, item_id=item_id, user_id=principal.user_id, bulk=meta.bulk
        )
    db.expire_all()
    return result


@router.get("/items/{item_id}", response_model=LibraryItemDetail)
def get_item(item_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> LibraryItemDetail:
    return service.detail(db, principal, item_id)


@router.patch("/items/{item_id}", response_model=LibraryItemDetail)
def update_item(
    item_id: uuid.UUID,
    body: ItemUpdate,
    principal: CurrentPrincipal,
    db: DbSession,
    if_match: Annotated[str | None, Header()] = None,
) -> LibraryItemDetail:
    return service.update_item(db, principal, item_id, body, _if_match(if_match))


@router.post("/items/{item_id}/archive", response_model=LibraryItemDetail)
def archive(item_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> LibraryItemDetail:
    return service.set_archived(db, principal, item_id, True)


@router.post("/items/{item_id}/restore", response_model=LibraryItemDetail)
def restore(item_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> LibraryItemDetail:
    return service.set_archived(db, principal, item_id, False)


@router.post("/items/{item_id}/share", response_model=LibraryItemDetail)
def share(item_id: uuid.UUID, body: ShareIn, principal: CurrentPrincipal, db: DbSession) -> LibraryItemDetail:
    return service.set_shared(db, principal, item_id, body.shared, body.reason)


@router.post("/items/{item_id}/versions", response_model=LibraryItemOut, status_code=201)
def new_version(
    item_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    file: Annotated[UploadFile, File()],
) -> LibraryItemOut:
    out, new_id = service.new_version(
        db, get_storage(settings), settings, principal, item_id, IncomingFile(file.filename or "file", file.file)
    )
    processing.schedule_library_index(db, tenant_id=principal.tenant_id, item_id=new_id, user_id=principal.user_id)
    return out


def _reindex(
    item_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings, retag: bool
) -> LibraryItemDetail:
    item = service.get_item(db, principal, item_id)
    if not service.can_curate(principal, item):
        raise Forbidden("Only library curators can do this.", code="cannot_approve")
    if not settings.ai_enabled:
        raise AppError("AI features are switched off for this deployment.", code="ai_disabled")
    if item.index_status == "processing":
        raise Conflict("The item is being indexed.", code="indexing")
    item.index_status = "pending"
    db.commit()
    processing.schedule_library_index(
        db, tenant_id=principal.tenant_id, item_id=item_id, user_id=principal.user_id, retag=retag
    )
    return service.detail(db, principal, item_id)


@router.post("/items/{item_id}/reindex", response_model=LibraryItemDetail)
def reindex(item_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> LibraryItemDetail:
    return _reindex(item_id, principal, db, settings, retag=False)


@router.post("/items/{item_id}/retag", response_model=LibraryItemDetail)
def retag(item_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> LibraryItemDetail:
    return _reindex(item_id, principal, db, settings, retag=True)


@router.get("/items/{item_id}/pages/{page_no}", response_model=LibraryPageOut)
def item_page(item_id: uuid.UUID, page_no: int, principal: CurrentPrincipal, db: DbSession) -> LibraryPageOut:
    return service.page(db, principal, item_id, page_no)


@router.get("/items/{item_id}/download")
def download(
    item_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> StreamingResponse:
    item = service.get_item(db, principal, item_id)
    if not item.storage_key or item.scan_status not in ("clean", "skipped"):
        raise NotFound()
    return StreamingResponse(
        get_storage(settings).iter_bytes(item.storage_key),
        media_type=item.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(item.filename or 'file')}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/search", response_model=list[SearchHit])
def search(body: SearchIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> list[SearchHit]:
    """Hybrid search over the caller's domains + SHARED (optionally one domain); keyword-only if AI is off."""
    domains = {d.id: d.code for d in db.query(BusinessDomain).filter(BusinessDomain.tenant_id == principal.tenant_id)}
    ids = [d for d in principal.domain_ids if d in domains]
    if body.domain and body.domain != "SHARED":
        ids = [d for d in ids if domains[d] == body.domain]
    vec = None
    if settings.ai_enabled:
        try:
            vec = (
                get_ai_client(settings)
                .embed(
                    db,
                    EmbedRequest(
                        texts=[body.query], purpose="query", tenant_id=principal.tenant_id, user_id=principal.user_id
                    ),
                )
                .vectors[0]
            )
        except (AiError, AiUnavailable):
            vec = None  # keyword search still works
    hits = lib_search.search(
        db,
        tenant_id=principal.tenant_id,
        domain_ids=ids,
        query=body.query,
        query_vector=vec,
        k=body.k,
        approved_only=body.approved_only,
    )
    db.commit()
    return [
        SearchHit(
            chunk_id=str(h.chunk_id),
            item_id=str(h.item_id),
            item_name=h.item_name,
            page_from=h.page_from,
            page_to=h.page_to,
            heading=h.heading,
            snippet=h.text[:600],
            score=round(h.score, 5),
            domain_code=domains.get(h.business_domain_id, "?"),
            is_shared=h.is_shared,
        )
        for h in hits
    ]


@router.get("/taxonomy", response_model=list[DimensionOut])
def taxonomy(
    principal: CurrentPrincipal,
    db: DbSession,
    include_inactive: Annotated[bool, Query(alias="includeInactive")] = False,
) -> list[DimensionOut]:
    return service.taxonomy(db, principal, include_inactive)


@router.post("/taxonomy/{key}/values", response_model=list[DimensionOut], status_code=201)
def add_tag_value(key: str, body: TagValueIn, principal: CurrentPrincipal, db: DbSession) -> list[DimensionOut]:
    return service.add_tag_value(db, principal, key, body.value, body.domain)


@router.patch("/taxonomy/values/{value_id}", response_model=list[DimensionOut])
def update_tag_value(
    value_id: uuid.UUID, body: TagValueUpdate, principal: CurrentPrincipal, db: DbSession
) -> list[DimensionOut]:
    return service.set_tag_value_active(db, principal, value_id, body.is_active)


@router.get("/guidelines/{domain}", response_model=GuidelineOut)
def get_guideline(domain: str, principal: CurrentPrincipal, db: DbSession) -> GuidelineOut:
    return service.get_domain_guideline(db, principal, domain)


@router.put("/guidelines/{domain}", response_model=GuidelineOut)
def put_guideline(domain: str, body: GuidelineIn, principal: CurrentPrincipal, db: DbSession) -> GuidelineOut:
    return service.set_domain_guideline(db, principal, domain, body.text)
