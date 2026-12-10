"""Phase 12 API: master proposal TOC catalogue, per-RFP outline, master-code tagging, architecture, exports."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Query, UploadFile
from fastapi.responses import Response

from yrfp.auth.deps import AppSettings, CurrentPrincipal, DbSession
from yrfp.export.schemas import ExportOut
from yrfp.export.service import export_outs
from yrfp.files.storage import get_storage
from yrfp.outline import service as svc
from yrfp.outline.schemas import (
    ApplyOwnersOut,
    ArchitectureCandidate,
    ArchitectureChoiceIn,
    CatalogOut,
    ClauseOut,
    MasterCodeIn,
    OutlineExportIn,
    OutlineOut,
    OutlinePatch,
    TagRunOut,
)

catalog_router = APIRouter(prefix="/master-catalogs", tags=["outline"])
rfp_router = APIRouter(prefix="/rfps", tags=["outline"])
section_router = APIRouter(prefix="/sections", tags=["outline"])


@catalog_router.get("/{catalog_id}", response_model=CatalogOut)
def get_catalog(catalog_id: str, principal: CurrentPrincipal) -> CatalogOut:
    return svc.catalog_out(catalog_id)


@rfp_router.get("/{rfp_id}/outline", response_model=OutlineOut)
def get_outline(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> OutlineOut:
    return svc.overview(db, principal, rfp_id)


@rfp_router.patch("/{rfp_id}/outline", response_model=OutlineOut)
def patch_outline(rfp_id: uuid.UUID, body: OutlinePatch, principal: CurrentPrincipal, db: DbSession) -> OutlineOut:
    return svc.update(db, principal, rfp_id, body)


@rfp_router.post("/{rfp_id}/outline/tagging", response_model=TagRunOut, status_code=202)
def start_tagging(
    rfp_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    only_untagged: Annotated[bool, Query(alias="onlyUntagged")] = True,
) -> TagRunOut:
    job_id, status = svc.start_tagging(db, principal, settings, rfp_id, only_untagged)
    return TagRunOut(job_id=job_id, status=status)


@rfp_router.post("/{rfp_id}/outline/apply-owners", response_model=ApplyOwnersOut)
def apply_owners(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> ApplyOwnersOut:
    return svc.apply_owners(db, principal, rfp_id)


@rfp_router.get("/{rfp_id}/outline/architecture/candidates", response_model=list[ArchitectureCandidate])
def architecture_candidates(
    rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> list[ArchitectureCandidate]:
    return svc.architecture_candidates(db, principal, settings, get_storage(settings), rfp_id)


@rfp_router.put("/{rfp_id}/outline/architecture", response_model=OutlineOut)
def choose_architecture(
    rfp_id: uuid.UUID, body: ArchitectureChoiceIn, principal: CurrentPrincipal, db: DbSession
) -> OutlineOut:
    return svc.choose_architecture(db, principal, rfp_id, body)


@rfp_router.post("/{rfp_id}/outline/architecture/upload", response_model=OutlineOut)
def upload_architecture(
    rfp_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    file: Annotated[UploadFile, File()],
) -> OutlineOut:
    data = file.file.read(svc.MAX_IMAGE + 1)
    return svc.upload_architecture(
        db, principal, settings, get_storage(settings), rfp_id, file.filename or "drawing", data
    )


@rfp_router.get("/{rfp_id}/outline/architecture/image")
def architecture_image(
    rfp_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    asset_id: Annotated[str | None, Query(alias="assetId", max_length=40)] = None,
) -> Response:
    data, ctype = svc.architecture_image(db, principal, get_storage(settings), rfp_id, asset_id)
    return Response(
        content=data,
        media_type=ctype,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"},
    )


@rfp_router.post("/{rfp_id}/outline/exports", response_model=ExportOut, status_code=202)
def create_export(
    rfp_id: uuid.UUID, body: OutlineExportIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> ExportOut:
    exp = svc.create_export(db, principal, settings, rfp_id, body)
    return export_outs(db, [exp])[0]


@section_router.put("/{section_id}/master-code", response_model=ClauseOut)
def set_master_code(section_id: uuid.UUID, body: MasterCodeIn, principal: CurrentPrincipal, db: DbSession) -> ClauseOut:
    return svc.set_master_code(db, principal, section_id, body.code)
