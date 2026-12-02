"""Phase 6 API: compliance (AI assessment, statements, verification, vocabularies, matrix export) and evidence."""

from __future__ import annotations

import io
import uuid
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import Response, StreamingResponse

from yrfp.auth.deps import AppSettings, CurrentPrincipal, DbSession
from yrfp.compliance import export
from yrfp.compliance import service as svc
from yrfp.compliance.schemas import (
    AssessIn,
    ComplianceOut,
    ComplianceRowOut,
    EvidenceLinkIn,
    EvidenceRequiredIn,
    EvidenceSummary,
    RowPatch,
    RunOut,
    SectionComplianceOut,
    SectionEvidenceOut,
    VerifyIn,
    VocabularyChoiceIn,
    VocabularyIn,
    VocabularyOut,
    VocabularyPatch,
)
from yrfp.core.errors import AppError
from yrfp.files.storage import get_storage

rfp_router = APIRouter(prefix="/rfps", tags=["compliance"])
section_router = APIRouter(prefix="/sections", tags=["compliance"])
router = APIRouter(tags=["compliance"])


@rfp_router.get("/{rfp_id}/compliance", response_model=ComplianceOut)
def compliance(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> ComplianceOut:
    return svc.overview(db, principal, rfp_id, settings.ai_enabled)


@rfp_router.post("/{rfp_id}/compliance/assess", response_model=RunOut, status_code=202)
def assess_all(
    rfp_id: uuid.UUID, body: AssessIn, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> RunOut:
    if not settings.ai_enabled:
        raise AppError("AI features are switched off for this deployment.", code="ai_disabled")
    run = svc.start_run(db, principal, rfp_id, override_reason=body.override_reason)
    out = svc.run_out(run)
    assert out is not None
    return out


@rfp_router.put("/{rfp_id}/compliance/vocabulary", status_code=204)
def choose_vocabulary(rfp_id: uuid.UUID, body: VocabularyChoiceIn, principal: CurrentPrincipal, db: DbSession) -> None:
    svc.set_rfp_vocabulary(db, principal, rfp_id, svc._uuid(body.vocabulary_id, "vocabulary"))


@rfp_router.get("/{rfp_id}/compliance/export")
def export_matrix(
    rfp_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    format: Literal["xlsx", "docx"] = "xlsx",
    vocabulary: str | None = None,
    internal: Annotated[bool, Query(description="Add the internal review sheet (XLSX only)")] = False,
) -> Response:
    data = export.prepare(db, principal, rfp_id, svc._uuid(vocabulary, "vocabulary") if vocabulary else None)
    if format == "xlsx":
        body, media = export.to_xlsx(data, include_internal=internal), export.XLSX_TYPE
    else:
        body, media = export.to_docx(data), export.DOCX_TYPE
    svc._audit(
        db,
        principal,
        data.rfp,
        "compliance.exported",
        data.rfp.id,
        entity_type="rfp",
        after={
            "format": format,
            "vocabulary": data.vocabulary.name,
            "rows": len(data.rows),
            "internal": internal,
            "unverified": data.unverified,
        },
    )
    db.commit()
    name = f"Table of Compliance - {data.rfp.title}"[:150] + f".{format}"
    return Response(
        content=body,
        media_type=media,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
            "X-Unverified-Rows": str(data.unverified),
            "X-Content-Type-Options": "nosniff",
        },
    )


@rfp_router.get("/{rfp_id}/evidence", response_model=EvidenceSummary)
def evidence_summary(rfp_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> EvidenceSummary:
    return svc.evidence_summary(db, principal, rfp_id)


@section_router.get("/{section_id}/compliance", response_model=SectionComplianceOut)
def section_compliance(
    section_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> SectionComplianceOut:
    return svc.section_row(db, principal, section_id, settings.ai_enabled)


@section_router.patch("/{section_id}/compliance", response_model=ComplianceRowOut)
def update_row(section_id: uuid.UUID, body: RowPatch, principal: CurrentPrincipal, db: DbSession) -> ComplianceRowOut:
    return svc.update_row(db, principal, section_id, body)


@section_router.post("/{section_id}/compliance/verify", response_model=ComplianceRowOut)
def verify(section_id: uuid.UUID, body: VerifyIn, principal: CurrentPrincipal, db: DbSession) -> ComplianceRowOut:
    return svc.verify_row(db, principal, section_id, body)


@section_router.post("/{section_id}/compliance/assess", response_model=RunOut, status_code=202)
def assess_one(section_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings) -> RunOut:
    if not settings.ai_enabled:
        raise AppError("AI features are switched off for this deployment.", code="ai_disabled")
    s, _rfp = svc._section(db, principal, section_id)
    run = svc.start_run(db, principal, s.rfp_id, section_id=s.id)
    out = svc.run_out(run)
    assert out is not None
    return out


@section_router.get("/{section_id}/evidence", response_model=SectionEvidenceOut)
def section_evidence(section_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> SectionEvidenceOut:
    return svc.section_evidence(db, principal, section_id)


@section_router.post("/{section_id}/evidence/library", response_model=SectionEvidenceOut, status_code=201)
def link_library(
    section_id: uuid.UUID, body: EvidenceLinkIn, principal: CurrentPrincipal, db: DbSession
) -> SectionEvidenceOut:
    return svc.link_library_item(db, principal, section_id, svc._uuid(body.library_item_id, "library item"), body.note)


@section_router.post("/{section_id}/evidence/files", response_model=SectionEvidenceOut, status_code=201)
def upload_file(
    section_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    file: Annotated[UploadFile, File()],
    note: Annotated[str | None, Form(max_length=500)] = None,
) -> SectionEvidenceOut:
    data = io.BytesIO(file.file.read(settings.max_upload_bytes + 1))
    return svc.upload_evidence(
        db, get_storage(settings), settings, principal, section_id, file.filename or "file", data, note
    )


@section_router.delete("/{section_id}/evidence/{evidence_id}", response_model=SectionEvidenceOut)
def remove_evidence(
    section_id: uuid.UUID, evidence_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> SectionEvidenceOut:
    return svc.remove_evidence(db, principal, section_id, evidence_id)


@section_router.put("/{section_id}/evidence-required", response_model=SectionEvidenceOut)
def evidence_required(
    section_id: uuid.UUID, body: EvidenceRequiredIn, principal: CurrentPrincipal, db: DbSession
) -> SectionEvidenceOut:
    return svc.set_evidence_required(db, principal, section_id, body.required)


@router.get("/evidence/{evidence_id}/download")
def download_evidence(
    evidence_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> StreamingResponse:
    e = svc.evidence_file(db, principal, evidence_id)
    assert e.storage_key is not None
    return StreamingResponse(
        get_storage(settings).iter_bytes(e.storage_key),
        media_type=e.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(e.filename or 'file')}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/compliance/vocabularies", response_model=list[VocabularyOut])
def vocabularies(
    principal: CurrentPrincipal,
    db: DbSession,
    include_inactive: Annotated[bool, Query(alias="includeInactive")] = False,
) -> list[VocabularyOut]:
    return svc.list_vocabularies(db, principal, include_inactive)


@router.post("/compliance/vocabularies", response_model=VocabularyOut, status_code=201)
def create_vocabulary(body: VocabularyIn, principal: CurrentPrincipal, db: DbSession) -> VocabularyOut:
    return svc.create_vocabulary(db, principal, body)


@router.patch("/compliance/vocabularies/{vocab_id}", response_model=VocabularyOut)
def update_vocabulary(
    vocab_id: uuid.UUID, body: VocabularyPatch, principal: CurrentPrincipal, db: DbSession
) -> VocabularyOut:
    return svc.update_vocabulary(db, principal, vocab_id, body)
