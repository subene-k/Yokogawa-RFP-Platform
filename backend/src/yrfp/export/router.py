"""Phase 9 API: export templates (Settings) and RFP exports (Export tab)."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from yrfp.auth.deps import AppSettings, CurrentPrincipal, DbSession
from yrfp.core.errors import AppError
from yrfp.export import service as svc
from yrfp.export import templates as tpl
from yrfp.export.schemas import (
    ExportIn,
    ExportOptionsOut,
    ExportOut,
    ManifestIn,
    ManifestOut,
    OutlineItem,
    OverrideIn,
    PublishIn,
    ReadinessOut,
    TemplateOut,
    TemplatePatch,
)
from yrfp.files.storage import get_storage
from yrfp.files.validation import UploadRejected
from yrfp.library.schemas import LibraryItemOut

templates_router = APIRouter(prefix="/export-templates", tags=["export"])
rfp_router = APIRouter(prefix="/rfps", tags=["export"])
router = APIRouter(prefix="/exports", tags=["export"])


class FlagIn(BaseModel):
    value: bool


class RegenerateIn(BaseModel):
    override: OverrideIn | None = None


def _file(data: bytes, media: str, name: str) -> Response:
    return Response(
        content=data,
        media_type=media,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _one(db: DbSession, principal: CurrentPrincipal, t_id: uuid.UUID) -> TemplateOut:
    return tpl.template_outs(db, principal, [tpl.get_template(db, principal, t_id)])[0]


# ------------------------------------------------------------------------------------------------ templates


@templates_router.get("", response_model=list[TemplateOut])
def list_templates(
    principal: CurrentPrincipal,
    db: DbSession,
    include_archived: Annotated[bool, Query(alias="includeArchived")] = False,
    all_versions: Annotated[bool, Query(alias="allVersions")] = False,
) -> list[TemplateOut]:
    return tpl.list_templates(db, principal, include_archived=include_archived, all_versions=all_versions)


@templates_router.post("", response_model=TemplateOut, status_code=201)
def upload_template(
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    data: Annotated[str, Form(description="JSON: {name, description?, businessDomain, proposalTypeCodes?, isShared?}")],
    file: Annotated[UploadFile, File()],
) -> TemplateOut:
    """Upload a Word master (.docx). It is analysed at once (status needs_review) and must be accepted.
    Chapter guidance is inferred from titles; AI guidance is on demand (``suggest-guidance``)."""
    meta = tpl.parse_meta(data)
    try:
        t = tpl.upload(db, principal, settings, get_storage(settings), meta, file.filename or "", file.file.read())
    except UploadRejected as exc:
        raise AppError(str(exc), code="upload_rejected") from exc
    return _one(db, principal, t.id)


@templates_router.post("/{template_id}/suggest-guidance", status_code=202)
def suggest_guidance(
    template_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> dict[str, str]:
    """AI guidance (light tier) for chapters nobody edited. On demand, so uploads never spend AI budget."""
    tpl.require_manager(principal)
    t = tpl.get_template(db, principal, template_id)
    if not settings.ai_enabled:
        raise AppError("AI is switched off for this deployment.", code="ai_disabled")
    from yrfp.summary.processing import schedule_template_guidance

    job = schedule_template_guidance(db, tenant_id=t.tenant_id, template_id=t.id, user_id=principal.user_id)
    return {"jobId": str(job.id), "status": job.status}


@templates_router.get("/{template_id}", response_model=TemplateOut)
def get_template(template_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> TemplateOut:
    return _one(db, principal, template_id)


@templates_router.patch("/{template_id}", response_model=TemplateOut)
def patch_template(
    template_id: uuid.UUID, body: TemplatePatch, principal: CurrentPrincipal, db: DbSession
) -> TemplateOut:
    t = tpl.patch(db, principal, str(template_id), body)
    return _one(db, principal, t.id)


@templates_router.get("/{template_id}/versions", response_model=list[TemplateOut])
def template_versions(template_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> list[TemplateOut]:
    return tpl.versions(db, principal, str(template_id))


@templates_router.post("/{template_id}/versions", response_model=TemplateOut, status_code=201)
def upload_version(
    template_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    file: Annotated[UploadFile, File()],
) -> TemplateOut:
    """Upload a new file for the template: a new version, analysed, to be accepted and activated."""
    try:
        t = tpl.upload_version(
            db, principal, settings, get_storage(settings), str(template_id), file.filename or "", file.file.read()
        )
    except UploadRejected as exc:
        raise AppError(str(exc), code="upload_rejected") from exc
    return _one(db, principal, t.id)


@templates_router.get("/{template_id}/manifest", response_model=ManifestOut)
def get_manifest(template_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> ManifestOut:
    return tpl.manifest(db, principal, str(template_id))


@templates_router.put("/{template_id}/manifest", response_model=ManifestOut)
def put_manifest(
    template_id: uuid.UUID, body: ManifestIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> ManifestOut:
    """Save manifest edits; ``accept: true`` = Save & Accept (status ready; first accepted version becomes active)."""
    tpl.update_manifest(db, principal, str(template_id), body, get_storage(settings))
    return tpl.manifest(db, principal, str(template_id))


@templates_router.post("/{template_id}/reanalyse", response_model=ManifestOut)
def reanalyse(template_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> ManifestOut:
    """Analyse the file again; chapters and placeholders someone edited keep their settings."""
    tpl.reanalyse(db, principal, get_storage(settings), str(template_id))
    return tpl.manifest(db, principal, str(template_id))


@templates_router.post("/{template_id}/activate", response_model=TemplateOut)
def activate(template_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> TemplateOut:
    t = tpl.activate(db, principal, str(template_id))
    return _one(db, principal, t.id)


@templates_router.post("/{template_id}/default", response_model=TemplateOut)
def set_default(template_id: uuid.UUID, body: FlagIn, principal: CurrentPrincipal, db: DbSession) -> TemplateOut:
    t = tpl.set_default(db, principal, str(template_id), body.value)
    return _one(db, principal, t.id)


@templates_router.post("/{template_id}/archive", response_model=TemplateOut)
def archive(template_id: uuid.UUID, body: FlagIn, principal: CurrentPrincipal, db: DbSession) -> TemplateOut:
    t = tpl.archive(db, principal, str(template_id), body.value)
    return _one(db, principal, t.id)


@templates_router.get("/{template_id}/preview", response_model=list[OutlineItem])
def template_preview(
    template_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> list[OutlineItem]:
    return tpl.preview(db, principal, get_storage(settings), str(template_id))


@templates_router.get("/{template_id}/download")
def template_download(
    template_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> Response:
    t = tpl.get_template(db, principal, template_id)
    return _file(tpl.read_file(get_storage(settings), t), tpl.DOCX_TYPE, t.filename)


# ------------------------------------------------------------------------------------------------ exports


@rfp_router.get("/{rfp_id}/export/options", response_model=ExportOptionsOut)
def export_options(
    rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> ExportOptionsOut:
    """Templates usable for this RFP (suggested first) and Excel questionnaires that can be filled."""
    return svc.options(db, principal, settings, rfp_id)


@rfp_router.post("/{rfp_id}/export/readiness", response_model=ReadinessOut)
def export_readiness(
    rfp_id: uuid.UUID, body: ExportIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> ReadinessOut:
    """Validation report for the chosen template / questionnaire (nothing is generated)."""
    return svc.readiness(db, principal, settings, rfp_id, body)


@rfp_router.post("/{rfp_id}/exports", response_model=ExportOut, status_code=202)
def create_export(
    rfp_id: uuid.UUID, body: ExportIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> ExportOut:
    """Generate a new export version. Blocked by open issues unless ``override.reason`` is given by a user with
    ``override_export_validation`` (audited)."""
    exp = svc.create_export(db, principal, settings, rfp_id, body)
    return svc.export_outs(db, [exp])[0]


@rfp_router.get("/{rfp_id}/exports", response_model=list[ExportOut])
def list_exports(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> list[ExportOut]:
    return svc.list_exports(db, principal, rfp_id)


@router.get("/{export_id}", response_model=ExportOut)
def get_export(export_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> ExportOut:
    return svc.get_export(db, principal, str(export_id))


@router.get("/{export_id}/download")
def download(
    export_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    format: Annotated[Literal["docx", "pdf", "xlsx", "commercial"], Query()] = "docx",
) -> Response:
    data, media, name = svc.download(db, principal, get_storage(settings), str(export_id), format)
    return _file(data, media, name)


@router.get("/{export_id}/preview", response_model=list[OutlineItem])
def preview(
    export_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> list[OutlineItem]:
    return svc.preview(db, principal, get_storage(settings), str(export_id))


@router.post("/{export_id}/regenerate", response_model=ExportOut, status_code=202)
def regenerate(
    export_id: uuid.UUID, body: RegenerateIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> ExportOut:
    """A new version with the same template (its active version) and options, from the current answers."""
    exp = svc.regenerate(db, principal, settings, str(export_id), body.override)
    return svc.export_outs(db, [exp])[0]


@router.post("/{export_id}/publish", response_model=LibraryItemOut, status_code=201)
def publish(
    export_id: uuid.UUID, body: PublishIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> LibraryItemOut:
    """Publish the Word export to the Content Library as a draft item (for curation and approval)."""
    from yrfp.library.service import _outs as library_outs

    item = svc.publish(db, principal, settings, get_storage(settings), str(export_id), body.name)
    return library_outs(db, [item])[0]


@router.delete("/{export_id}", status_code=204)
def delete(export_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> None:
    svc.delete_export(db, principal, str(export_id))
