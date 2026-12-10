"""RFP export (Phase 9): readiness validation, export versions, rendering job, downloads, publish, delete.

Readiness (AI_WORKFLOW §9 step 2, BR-045) is deterministic. Blocking checks — unanswered, pending review, unapproved,
non-compliant mandatory, missing evidence, empty required template chapters, unresolved placeholders — stop the
export unless a user with ``override_export_validation`` gives a reason; the override and the bypassed checks are
audited. The answers used are frozen in ``exports.snapshot`` when the export is requested, so the rendered document
always matches what was validated, and the snapshot is the record of what was sent.
"""

from __future__ import annotations

import hashlib
import io
import re
import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from yrfp.ai.client import AiClient
from yrfp.audit import service as audit
from yrfp.auth.principal import Principal
from yrfp.collab.service import DONE
from yrfp.compliance import service as comp
from yrfp.core.config import Settings
from yrfp.core.errors import AppError, Conflict, Forbidden, NotFound
from yrfp.export import ai as export_ai
from yrfp.export import docx_tools as dt
from yrfp.export import pdf as pdfconv
from yrfp.export import render as rd
from yrfp.export import templates as tpl
from yrfp.export import xlsx_fill
from yrfp.export.schemas import (
    CheckItem,
    ExportIn,
    ExportOptionsOut,
    ExportOut,
    OutlineItem,
    PlaceholderValue,
    QuestionnaireOption,
    ReadinessCheck,
    ReadinessOut,
    TemplateOption,
    TemplateSettings,
)
from yrfp.files import scanner
from yrfp.files.storage import Storage, new_key
from yrfp.models import (
    BusinessDomain,
    DomainMembership,
    LibraryItem,
    LibraryItemProposalType,
    Rfp,
    RfpFile,
    Section,
    User,
)
from yrfp.models.export import Export, ExportTemplate, TemplatePlaceholder, TemplateSection
from yrfp.requirements.service import _ordered
from yrfp.rfps import access
from yrfp.rfps import proposal_types as ptypes
from yrfp.rfps.schemas import UserBrief

log = structlog.get_logger(__name__)

DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PDF_TYPE = "application/pdf"
MAX_ITEMS_PER_CHECK = 50
_DEVIATION = frozenset({"deviation", "exception", "alternative"})
_AI_FAIL = frozenset({"non_compliant", "missing"})


def _now() -> datetime:
    return datetime.now(UTC)


def _date(d: datetime | None) -> str | None:
    if d is None:
        return None
    return f"{d.day} {d.strftime('%B %Y')}"


def _uuid(value: str | None, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise AppError(f"Invalid {what}.", code="invalid_id") from exc


def _safe_name(text: str) -> str:
    return re.sub(r"[^\w.\-() ]+", "_", text).strip()[:80] or "export"


# ------------------------------------------------------------------------------------------------ templates for RFP


def _rfp_domains(db: Session, rfp: Rfp) -> set[uuid.UUID]:
    return ptypes.rfp_domain_ids(db, rfp)


def _rfp_type_codes(db: Session, rfp: Rfp) -> set[str]:
    return {pt.code for pt, _ in ptypes.types_for_rfps(db, [rfp.id])[rfp.id]}


def usable_templates(db: Session, principal: Principal, rfp: Rfp) -> list[ExportTemplate]:
    domains = _rfp_domains(db, rfp)
    rows = db.execute(
        select(ExportTemplate).where(
            tpl.visible(principal),
            ExportTemplate.status == "ready",
            ExportTemplate.is_active.is_(True),
            ExportTemplate.archived_at.is_(None),
            (ExportTemplate.business_domain_id.in_(domains)) | ExportTemplate.is_shared.is_(True),
        )
    ).scalars()
    return list(rows)


def _template_for_rfp(db: Session, principal: Principal, rfp: Rfp, template_id: str | None) -> ExportTemplate:
    if not template_id:
        raise AppError("Choose an export template.", code="template_required")
    tid = _uuid(template_id, "template id")
    for t in usable_templates(db, principal, rfp):
        if t.id == tid:
            return t
    raise NotFound("This template cannot be used for this RFP (other domain, not accepted, inactive or archived).")


def options(db: Session, principal: Principal, settings: Settings, rfp_id: uuid.UUID) -> ExportOptionsOut:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    types = _rfp_type_codes(db, rfp)
    domains = {d.id: d.code for d in db.execute(select(BusinessDomain)).scalars()}
    templates = usable_templates(db, principal, rfp)
    suggested = _suggest(templates, rfp, types)
    out = [
        TemplateOption(
            id=str(t.id),
            name=t.name,
            version_no=t.version_no,
            domain_code=domains.get(t.business_domain_id, "?"),
            is_shared=t.is_shared,
            is_default=t.is_default,
            proposal_type_codes=list(t.proposal_type_codes or []),
            suggested=suggested is not None and t.id == suggested.id,
        )
        for t in sorted(templates, key=lambda x: (x.id != (suggested.id if suggested else None), x.name.lower()))
    ]
    return ExportOptionsOut(
        templates=out,
        questionnaires=_questionnaires(db, rfp),
        can_export=principal.can("export_rfp") and rfp.archived_at is None,
        can_override=principal.can("override_export_validation"),
        pdf_available=pdfconv.available(settings),
    )


def _suggest(templates: list[ExportTemplate], rfp: Rfp, types: set[str]) -> ExportTemplate | None:
    def score(t: ExportTemplate) -> tuple[int, int, int]:
        return (
            len(types & set(t.proposal_type_codes or [])),
            int(t.is_default and t.business_domain_id == rfp.business_domain_id),
            int(t.business_domain_id == rfp.business_domain_id),
        )

    return max(templates, key=score) if templates else None


def _questionnaires(db: Session, rfp: Rfp) -> list[QuestionnaireOption]:
    rows = db.execute(
        select(RfpFile.id, RfpFile.filename, func.count(Section.id))
        .join(Section, (Section.source_file_id == RfpFile.id) & Section.deleted_at.is_(None))
        .where(
            RfpFile.rfp_id == rfp.id,
            RfpFile.file_type == "xlsx",
            RfpFile.removed_at.is_(None),
            Section.node_kind == "leaf",
            Section.node_role == "requirement",
        )
        .group_by(RfpFile.id, RfpFile.filename)
    ).all()
    return [QuestionnaireOption(file_id=str(i), filename=n, requirements=int(c)) for i, n, c in rows]


# ------------------------------------------------------------------------------------------------ readiness


def _requirement_items(db: Session, rfp: Rfp) -> list[tuple[Section, bool]]:
    """Requirement leaves in document order with the groups above them: (section, is_group)."""
    rows = list(db.execute(select(Section).where(Section.rfp_id == rfp.id, Section.deleted_at.is_(None))).scalars())
    ordered = _ordered(rows)
    by_id = {s.id: s for s in rows}
    needed: set[uuid.UUID] = set()
    for s in ordered:
        if s.node_kind == "leaf" and s.node_role == "requirement":
            p = s.parent_id
            while p is not None and p not in needed and p in by_id:
                needed.add(p)
                p = by_id[p].parent_id
    out = []
    for s in ordered:
        if s.node_kind == "leaf" and s.node_role == "requirement":
            out.append((s, False))
        elif s.id in needed:
            out.append((s, True))
    return out


def _item(s: Section) -> CheckItem:
    return CheckItem(section_id=str(s.id), path=s.path, name=s.name[:200])


def _placeholder_values(
    db: Session, principal: Principal, rfp: Rfp, t: ExportTemplate, given: dict[str, str], next_version: int
) -> list[PlaceholderValue]:
    owner = db.get(User, rfp.owner_user_id)
    domain = db.get(BusinessDomain, rfp.business_domain_id)
    resolved = {
        "rfp.title": rfp.title,
        "rfp.customer": rfp.customer,
        "rfp.reference_number": rfp.reference_number,
        "rfp.vertical": rfp.vertical,
        "rfp.due_date": _date(rfp.due_at),
        "rfp.owner": owner.display_name if owner else None,
        "rfp.domain": domain.name if domain else None,
        "today": _date(_now()),
        "actor.name": principal.display_name,
        "export.version": str(next_version),
        "remove": "",
    }
    out = []
    for p in db.execute(
        select(TemplatePlaceholder).where(TemplatePlaceholder.template_id == t.id).order_by(TemplatePlaceholder.token)
    ).scalars():
        if p.binding == "constant":
            value = p.constant_value
        elif p.binding == "ask":
            value = None
        else:
            value = resolved.get(p.binding)
        override = (given.get(p.token) or "").strip()
        if override and (p.binding == "ask" or not value):
            value = override[:500]
        needs = value is None or (value == "" and p.binding != "remove")
        out.append(
            PlaceholderValue(token=p.token, label=p.label, binding=p.binding, value=value or None, needs_value=needs)
        )
    return out


def _approved(s: Section) -> bool:
    return (s.status or "") in DONE and not s.needs_reapproval


def readiness(
    db: Session,
    principal: Principal,
    settings: Settings,
    rfp_id: uuid.UUID,
    body: ExportIn,
) -> ReadinessOut:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    return _readiness(db, principal, settings, rfp, body)[0]


def _readiness(
    db: Session, principal: Principal, settings: Settings, rfp: Rfp, body: ExportIn
) -> tuple[ReadinessOut, dict[str, Any]]:
    """The readiness report plus the material for the snapshot (template, sections, values, items)."""
    hard: str | None = None
    t: ExportTemplate | None = None
    source: RfpFile | None = None
    leaves = comp.requirement_sections(db, rfp.id)
    if body.kind == "proposal":
        try:
            t = _template_for_rfp(db, principal, rfp, body.template_id)
        except (AppError, NotFound) as exc:
            hard = str(exc.detail if isinstance(exc, AppError) else exc)
    else:
        if not body.file_id:
            hard = "Choose the Excel questionnaire to fill."
        else:
            fid = _uuid(body.file_id, "file id")
            source = db.execute(
                select(RfpFile).where(RfpFile.id == fid, RfpFile.rfp_id == rfp.id, RfpFile.removed_at.is_(None))
            ).scalar_one_or_none()
            if source is None or source.file_type != "xlsx":
                hard = "Only an Excel (.xlsx) file of this RFP can be filled."
            elif source.scan_status not in ("clean", "skipped"):
                hard = "This file has not passed the malware scan."
            else:
                leaves = [s for s in leaves if s.source_file_id == source.id]
                if not leaves:
                    hard = "No requirements were extracted from this file."

    rows = {r.section_id: r for r in comp.build_rows(db, principal, rfp, leaves)}
    responses = comp.current_responses(db, [s.id for s in leaves])
    checks: list[ReadinessCheck] = []

    def add(key: str, label: str, items: list[Section], blocking: bool = True) -> None:
        checks.append(
            ReadinessCheck(
                key=key,
                label=label,
                count=len(items),
                blocking=blocking and bool(items),
                items=[_item(s) for s in items[:MAX_ITEMS_PER_CHECK]],
            )
        )

    unanswered = [s for s in leaves if s.id not in responses]
    pending = [s for s in leaves if s.id in responses and (s.status or "") == "submitted"]
    unapproved = [s for s in leaves if s.id in responses and (s.status or "") != "submitted" and not _approved(s)]
    noncompliant = []
    missing_evidence = []
    for s in leaves:
        r = rows.get(str(s.id))
        if r is None or r.skipped:
            continue
        if s.required_level == "mandatory":
            ai_bad = r.code is None and r.verdict is not None and r.verdict.ai_status in _AI_FAIL
            if (r.canonical in _DEVIATION) or ai_bad:
                noncompliant.append(s)
        if r.evidence_required and r.evidence_count == 0:
            missing_evidence.append(s)
    add("unanswered", "Requirements without an answer", unanswered)
    add("pending_review", "Answers waiting for review", pending)
    add("unapproved", "Answers not approved (draft, changes requested or changed since approval)", unapproved)
    add(
        "non_compliant_mandatory",
        "Mandatory requirements with a deviation or a non-compliant assessment",
        noncompliant,
    )
    add("missing_evidence", "Requirements that need evidence but have none linked", missing_evidence)

    warnings: list[str] = []
    placeholders: list[PlaceholderValue] = []
    sections: list[TemplateSection] = []
    synthesis: list[dict[str, Any]] = []
    next_version = (
        db.execute(select(func.coalesce(func.max(Export.version_no), 0)).where(Export.rfp_id == rfp.id)).scalar_one()
        + 1
    )
    if t is not None:
        sections = list(
            db.execute(
                select(TemplateSection).where(TemplateSection.template_id == t.id).order_by(TemplateSection.ordinal)
            ).scalars()
        )
        approved_answers = [(s, responses[s.id]) for s in leaves if s.id in responses and _approved(s)]
        empty: list[str] = []
        parents: dict[int, str] = {}
        stack: list[TemplateSection] = []
        for sec in sections:
            while stack and stack[-1].heading_level >= sec.heading_level:
                stack.pop()
            if stack:
                parents[sec.ordinal] = stack[-1].heading_text
            stack.append(sec)
        for sec in sections:
            if sec.fill_mode != "synthesise" or sec.is_excluded:
                continue
            types = set(sec.requirement_types or [])
            answers = [(s, r) for s, r in approved_answers if not types or s.section_type in types]
            if not answers and not sec.is_optional:
                empty.append(sec.heading_text)
            synthesis.append(
                {
                    "ordinal": sec.ordinal,
                    "heading": sec.heading_text,
                    "parent": parents.get(sec.ordinal),
                    "guidance": sec.guidance,
                    "answers": [
                        {"ref": s.number or s.path, "name": s.name, "text": r.body_text}
                        for s, r in answers[: export_ai.MAX_ANSWERS]
                    ],
                }
            )
        checks.append(
            ReadinessCheck(
                key="missing_template_sections",
                label="Chapters to be written with no approved answer of their types (written from the content "
                "library and past proposals only)",
                count=len(empty),
                blocking=False,
                items=[CheckItem(section_id="", path=str(i + 1), name=h) for i, h in enumerate(empty)],
            )
        )
        placeholders = _placeholder_values(db, principal, rfp, t, body.values, next_version)
        missing_ph = [p for p in placeholders if p.needs_value]
        checks.append(
            ReadinessCheck(
                key="unresolved_placeholders",
                label="Placeholders without a value",
                count=len(missing_ph),
                blocking=bool(missing_ph),
                items=[CheckItem(section_id="", path=p.token, name=p.label) for p in missing_ph],
            )
        )
        if synthesis and not settings.ai_enabled:
            warnings.append("AI is switched off: chapters set to 'write from answers' keep the template text instead.")
        if t.warnings:
            warnings.extend(f"Template: {w}" for w in t.warnings)
    include_compliance = body.include_compliance
    if include_compliance is None and t is not None:
        include_compliance = TemplateSettings.model_validate(t.settings or {}).include_compliance
    unverified = sum(1 for r in rows.values() if r.code and r.verification != "verified")
    if (include_compliance or body.kind == "questionnaire") and unverified:
        warnings.append(f"{unverified} compliance code(s) are not verified by a person yet.")
    if body.include_pdf and body.kind == "proposal" and not pdfconv.available(settings):
        warnings.append("PDF conversion is not available on this server; only the Word file is produced.")

    ready = hard is None and not any(c.blocking for c in checks)
    out = ReadinessOut(
        kind=body.kind,
        template_id=str(t.id) if t else None,
        file_id=str(source.id) if source else None,
        ready=ready,
        hard_block=hard,
        checks=checks,
        placeholders=placeholders,
        warnings=warnings,
        can_export=principal.can("export_rfp") and rfp.archived_at is None,
        can_override=principal.can("override_export_validation"),
        ai_enabled=settings.ai_enabled,
    )
    material = {
        "template": t,
        "source": source,
        "leaves": leaves,
        "rows": rows,
        "responses": responses,
        "synthesis": synthesis,
        "placeholders": placeholders,
        "include_compliance": bool(include_compliance),
        "next_version": next_version,
    }
    return out, material


# ------------------------------------------------------------------------------------------------ create


def _snapshot(db: Session, rfp: Rfp, material: dict[str, Any], body: ExportIn) -> dict[str, Any]:
    rows, responses = material["rows"], material["responses"]
    leaf_ids = {s.id for s in material["leaves"]}
    items = []
    tree = _requirement_items(db, rfp)
    min_depth = min((s.depth for s, _ in tree), default=0)
    for s, is_group in tree:
        if not is_group and s.id not in leaf_ids:
            continue
        r = rows.get(str(s.id))
        resp = responses.get(s.id)
        label = r.code if r else None
        if r and r.code and r.code_label:
            label = f"{r.code} — {r.code_label}"
        items.append(
            {
                "sectionId": str(s.id),
                "path": s.path,
                "number": s.number,
                "name": s.name,
                "depth": max(0, s.depth - min_depth),
                "group": is_group,
                "text": "" if is_group else s.requirement_text,
                "response": resp.body_text if resp else None,
                "responseId": str(resp.id) if resp else None,
                "responseVersion": resp.version_no if resp else None,
                "status": s.status,
                "approved": _approved(s),
                "code": r.code if r else None,
                "codeLabel": label,
                "remark": r.remark if r else None,
                "page": s.source_page_from,
                "sourceFileId": str(s.source_file_id) if s.source_file_id else None,
            }
        )
    if body.kind == "questionnaire":  # only the file's requirements, no group headings
        items = [i for i in items if not i["group"]]
    return {"requirements": items, "synthesis": material["synthesis"], "takenAt": _now().isoformat()}


def create_export(db: Session, principal: Principal, settings: Settings, rfp_id: uuid.UUID, body: ExportIn) -> Export:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    if not principal.can("export_rfp"):
        raise Forbidden("You do not have permission to export RFPs.", code="permission_denied")
    access.require_not_archived(rfp)
    report, material = _readiness(db, principal, settings, rfp, body)
    if report.hard_block:
        raise Conflict(report.hard_block, code="export_not_possible")
    blocking = [c for c in report.checks if c.blocking]
    if blocking and body.override is None:
        raise Conflict(
            "The export is blocked: " + "; ".join(f"{c.label} ({c.count})" for c in blocking) + ".",
            code="export_blocked",
            extra={"checks": [c.key for c in blocking]},
        )
    if blocking and not principal.can("override_export_validation"):
        raise Forbidden(
            "Only users allowed to override export validation can export with open issues.",
            code="override_not_permitted",
        )
    t: ExportTemplate | None = material["template"]
    source: RfpFile | None = material["source"]
    tsettings = TemplateSettings.model_validate(t.settings or {}) if t else TemplateSettings()
    include_text = body.include_requirement_text
    if include_text is None:
        include_text = tsettings.include_requirement_text
    exp = Export(
        tenant_id=rfp.tenant_id,
        rfp_id=rfp.id,
        kind=body.kind,
        version_no=material["next_version"],
        template_id=t.id if t else None,
        template_name=t.name if t else None,
        template_version_no=t.version_no if t else None,
        template_sha256=t.sha256 if t else None,
        source_file_id=source.id if source else None,
        status="queued",
        pdf_status="pending" if (body.include_pdf and body.kind == "proposal") else "none",
        options={
            "includePdf": bool(body.include_pdf and body.kind == "proposal"),
            "includeCompliance": material["include_compliance"],
            "includeRequirementText": include_text,
            "chapterTitle": tsettings.chapter_title,
            "updateToc": tsettings.update_toc,
        },
        values={p.token: p.value for p in material["placeholders"]},
        validation={
            "checks": [
                {"key": c.key, "label": c.label, "count": c.count, "blocking": c.blocking} for c in report.checks
            ],
            "warnings": report.warnings,
            "ready": report.ready,
        },
        override_reason=body.override.reason.strip() if blocking and body.override else None,
        override_by=principal.user_id if blocking and body.override else None,
        snapshot=_snapshot(db, rfp, material, body),
        created_by=principal.user_id,
    )
    db.add(exp)
    db.flush()
    after = {
        "version": exp.version_no,
        "kind": exp.kind,
        "template": t.name if t else None,
        "templateVersion": t.version_no if t else None,
        "templateSha256": t.sha256 if t else None,
        "file": source.filename if source else None,
    }
    _audit(db, principal, rfp, exp, "export.create", after=after)
    if blocking:
        _audit(
            db,
            principal,
            rfp,
            exp,
            "export.override",
            after={"reason": exp.override_reason, "bypassed": {c.key: c.count for c in blocking}},
        )
    db.commit()
    from yrfp.summary.processing import schedule_export

    job = schedule_export(db, tenant_id=rfp.tenant_id, export_id=exp.id, user_id=principal.user_id)
    fresh = db.get(Export, exp.id)
    assert fresh is not None
    if fresh.job_id is None:
        fresh.job_id = job.id
        db.commit()
    return fresh


def _audit(db: Session, principal: Principal, rfp: Rfp, exp: Export, action: str, **kw: Any) -> None:
    audit.record(
        db,
        tenant_id=rfp.tenant_id,
        actor=principal,
        action=action,
        entity_type="export",
        entity_id=exp.id,
        business_domain_id=rfp.business_domain_id,
        request_id=principal.request_id,
        ip_hash=principal.ip_hash,
        **kw,
    )


# ------------------------------------------------------------------------------------------------ worker


def run_export(db: Session, settings: Settings, storage: Storage, ai: AiClient, export_id: uuid.UUID) -> Export:
    exp = db.get(Export, export_id)
    if exp is None or exp.status not in ("queued", "rendering"):
        raise NotFound("Export not found or already processed.")
    exp.status = "rendering"
    db.commit()
    rfp = db.get(Rfp, exp.rfp_id)
    assert rfp is not None
    try:
        if exp.kind == "proposal" and (exp.options or {}).get("mode") == "master_toc":
            from yrfp.outline import exporter as outline_exporter  # local: outline imports export helpers

            outline_exporter.run(db, settings, storage, ai, rfp, exp)
        elif exp.kind == "proposal":
            _render_proposal(db, settings, storage, ai, rfp, exp)
        else:
            _fill_questionnaire(db, storage, rfp, exp)
        exp.status = "ready"
    except (rd.RenderError, ValueError) as exc:
        db.rollback()
        exp = db.get(Export, export_id)
        assert exp is not None
        exp.status, exp.error = "failed", str(exc)[:1000]
        if exp.pdf_status == "pending":
            exp.pdf_status = "none"
    exp.finished_at = _now()
    db.commit()
    if exp.status == "ready" and exp.pdf_status == "pending":
        # The DOCX / XLSX are downloadable from here; the PDF (LibreOffice, the slowest step) follows.
        _make_pdf(db, settings, storage, exp)
    return exp


def _make_pdf(db: Session, settings: Settings, storage: Storage, exp: Export) -> None:
    try:
        if not exp.docx_key:
            exp.pdf_status = "none"
        else:
            with storage.open(exp.docx_key) as fh:
                res = pdfconv.to_pdf(fh.read(), settings)
            if res.data:
                pkey = new_key(f"exports/{exp.rfp_id}")
                storage.put(pkey, io.BytesIO(res.data))
                exp.pdf_key = pkey
            exp.pdf_status = res.status
            if res.note:
                exp.stats = {**(exp.stats or {}), "pdfNote": res.note}
    except Exception as exc:  # noqa: BLE001 - the DOCX stays available; the PDF is marked failed with a reason
        log.warning("export_pdf_failed", export_id=str(exp.id), error_type=type(exc).__name__)
        db.rollback()
        exp.pdf_status = "failed"
        exp.stats = {**(exp.stats or {}), "pdfNote": "The PDF could not be produced; the DOCX is available."}
    db.commit()


def _render_proposal(db: Session, settings: Settings, storage: Storage, ai: AiClient, rfp: Rfp, exp: Export) -> None:
    t = db.get(ExportTemplate, exp.template_id)
    if t is None:
        raise ValueError("The template no longer exists.")
    data = tpl.read_file(storage, t)
    if hashlib.sha256(data).hexdigest() != exp.template_sha256:
        raise ValueError("The stored template file does not match its recorded hash.")
    sections = list(
        db.execute(
            select(TemplateSection).where(TemplateSection.template_id == t.id).order_by(TemplateSection.ordinal)
        ).scalars()
    )
    synthesised: dict[int, list[str]] = {}
    synth_stats = []
    domains = frozenset(
        db.execute(select(DomainMembership.business_domain_id).where(DomainMembership.user_id == exp.created_by))
        .scalars()
        .all()
    )
    for item in exp.snapshot.get("synthesis", []):
        answers = [export_ai.Answer(a["ref"], a["name"], a["text"]) for a in item.get("answers", [])]
        library = _library_passages(db, ai, rfp, exp, domains, item)
        res = export_ai.synthesise(
            db,
            ai,
            rfp,
            heading=item["heading"],
            parent=item.get("parent"),
            guidance=item.get("guidance") or "",
            answers=answers,
            library=library,
            user_id=exp.created_by,
        )
        if res.paragraphs:
            synthesised[int(item["ordinal"])] = res.paragraphs
        synth_stats.append(
            {
                "chapter": item["heading"],
                "answers": len(answers),
                "library": [f"{x.title}{f' p.{x.page}' if x.page else ''}" for x in library],
                "status": "written" if res.paragraphs else "kept template text",
                "reason": res.error,
                "model": res.model,
            }
        )
    reqs = [
        rd.RequirementItem(
            path=i["path"],
            number=i.get("number"),
            name=i["name"],
            depth=int(i.get("depth") or 0),
            is_group=bool(i.get("group")),
            requirement_text=i.get("text") or "",
            response=i.get("response"),
            code_label=i.get("codeLabel"),
            remark=i.get("remark"),
        )
        for i in exp.snapshot.get("requirements", [])
    ]
    opts = exp.options
    owner = db.get(User, exp.created_by)
    result = rd.render(
        rd.RenderInput(
            template=data,
            sections=[rd.ManifestSection(s.ordinal, s.heading_text, s.fill_mode, s.is_excluded) for s in sections],
            placeholders={k: v for k, v in exp.values.items()},
            boilerplate=[b["text"] for b in (t.boilerplate or []) if b.get("strip", True)],
            styles=dict(t.styles or {}),
            requirements=reqs,
            synthesised=synthesised,
            chapter_title=opts.get("chapterTitle") or "Response to Customer Requirements",
            include_requirement_text=bool(opts.get("includeRequirementText", True)),
            include_compliance=bool(opts.get("includeCompliance")),
            update_fields=bool(opts.get("updateToc", True)),
            depth=int(TemplateSettings.model_validate(t.settings or {}).depth),
            title=rfp.title,
            author=owner.display_name if owner else None,
        )
    )
    key = new_key(f"exports/{rfp.id}")
    storage.put(key, io.BytesIO(result.data))
    exp.docx_key = key
    exp.output_sha256 = hashlib.sha256(result.data).hexdigest()
    stats = dict(result.stats)
    stats["synthesis"] = synth_stats
    leaves = [i for i in exp.snapshot.get("requirements", []) if not i["group"]]
    stats["unapprovedIncluded"] = sum(1 for i in leaves if i.get("response") and not i.get("approved"))
    stats["unanswered"] = sum(1 for i in leaves if not i.get("response"))
    exp.stats = stats
    db.commit()


def _library_passages(
    db: Session, ai: AiClient, rfp: Rfp, exp: Export, domains: frozenset[uuid.UUID], item: dict[str, Any]
) -> list[export_ai.Passage]:
    """Approved library content for a chapter (the creator's domains of this RFP, its proposal types)."""
    from yrfp.chat import retrieval as chat_retrieval

    query = " ".join(x for x in (item.get("parent"), item["heading"], item.get("guidance"), rfp.title) if x)
    try:
        hits = chat_retrieval.library(
            db,
            ai,
            rfp=rfp,
            principal_domains=domains,
            tenant_id=rfp.tenant_id,
            user_id=exp.created_by,
            query=query[:1000],
            k=export_ai.MAX_PASSAGES,
        )
    except Exception:  # noqa: BLE001 - retrieval is best effort; the chapter is then written from answers only
        return []
    return [export_ai.Passage(title=h.title, page=h.page, text=h.text) for h in hits]


def _fill_questionnaire(db: Session, storage: Storage, rfp: Rfp, exp: Export) -> None:
    f = db.get(RfpFile, exp.source_file_id)
    if f is None:
        raise ValueError("The questionnaire file no longer exists.")
    with storage.open(f.storage_key) as fh:
        data = fh.read()
    items = [
        xlsx_fill.QuestionItem(
            section_id=i["sectionId"],
            number=i.get("number"),
            name=i["name"],
            requirement_text=i.get("text") or "",
            sheet_index=i.get("page"),
            response=i.get("response"),
            code=i.get("code"),
        )
        for i in exp.snapshot.get("requirements", [])
        if not i["group"]
    ]
    try:
        result = xlsx_fill.fill(data, items)
    except Exception as exc:  # openpyxl raises many types for damaged workbooks
        raise ValueError("The Excel file could not be opened for filling.") from exc
    key = new_key(f"exports/{rfp.id}")
    storage.put(key, io.BytesIO(result.data))
    exp.xlsx_key = key
    exp.output_sha256 = hashlib.sha256(result.data).hexdigest()
    exp.stats = result.stats


# ------------------------------------------------------------------------------------------------ read / manage


def _get(db: Session, principal: Principal, export_id: str) -> tuple[Export, Rfp]:
    eid = _uuid(export_id, "export id")
    exp = db.execute(select(Export).where(Export.id == eid, Export.deleted_at.is_(None))).scalar_one_or_none()
    if exp is None:
        raise NotFound("Export not found.")
    rfp = access.get_visible_rfp(db, principal, exp.rfp_id)
    return exp, rfp


def export_outs(db: Session, items: list[Export]) -> list[ExportOut]:
    users = {
        u.id: UserBrief(id=str(u.id), display_name=u.display_name, email=u.email)
        for u in db.execute(
            select(User).where(
                User.id.in_({i.created_by for i in items} | {i.override_by for i in items if i.override_by})
            )
        ).scalars()
    }
    out = []
    for e in items:
        downloads: list[Any] = []
        if e.status == "ready":
            downloads += ["docx"] if e.docx_key else []
            downloads += ["pdf"] if e.pdf_key else []
            downloads += ["xlsx"] if e.xlsx_key else []
            downloads += ["commercial"] if (e.stats or {}).get("commercialKey") else []
        out.append(
            ExportOut(
                id=str(e.id),
                rfp_id=str(e.rfp_id),
                kind=e.kind,
                version_no=e.version_no,
                status=e.status,
                pdf_status=e.pdf_status,
                template_id=str(e.template_id) if e.template_id else None,
                template_name=e.template_name,
                template_version_no=e.template_version_no,
                template_sha256=e.template_sha256,
                source_file_id=str(e.source_file_id) if e.source_file_id else None,
                options=e.options,
                validation=e.validation,
                override_reason=e.override_reason,
                override_by=users.get(e.override_by) if e.override_by else None,
                stats=e.stats,
                error=e.error,
                output_sha256=e.output_sha256,
                published_item_id=str(e.published_item_id) if e.published_item_id else None,
                created_at=e.created_at,
                created_by=users.get(e.created_by),
                finished_at=e.finished_at,
                downloads=downloads,
            )
        )
    return out


def list_exports(db: Session, principal: Principal, rfp_id: uuid.UUID) -> list[ExportOut]:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    rows = list(
        db.execute(
            select(Export)
            .where(Export.rfp_id == rfp.id, Export.deleted_at.is_(None))
            .order_by(Export.version_no.desc())
        ).scalars()
    )
    return export_outs(db, rows)


def get_export(db: Session, principal: Principal, export_id: str) -> ExportOut:
    exp, _ = _get(db, principal, export_id)
    return export_outs(db, [exp])[0]


def download(db: Session, principal: Principal, storage: Storage, export_id: str, fmt: str) -> tuple[bytes, str, str]:
    exp, rfp = _get(db, principal, export_id)
    if not principal.can("export_rfp"):
        raise Forbidden("You do not have permission to download exports.", code="permission_denied")
    key = {
        "docx": exp.docx_key,
        "pdf": exp.pdf_key,
        "xlsx": exp.xlsx_key,
        "commercial": (exp.stats or {}).get("commercialKey"),
    }.get(fmt)
    if exp.status != "ready" or not key:
        raise NotFound("This file is not available for this export.")
    with storage.open(key) as fh:
        data = fh.read()
    ctype = {"docx": DOCX_TYPE, "pdf": PDF_TYPE, "xlsx": XLSX_TYPE, "commercial": DOCX_TYPE}[fmt]
    if exp.kind == "questionnaire" and exp.source_file_id:
        f = db.get(RfpFile, exp.source_file_id)
        stem = (f.filename.rsplit(".", 1)[0] if f else "questionnaire") + f" (filled v{exp.version_no})"
    else:
        stem = f"{rfp.title} v{exp.version_no}"
    if (exp.options or {}).get("mode") == "master_toc":
        label = "customer" if exp.options.get("variant") == "customer" else "internal draft"
        stem = f"{rfp.title} v{exp.version_no} ({label})"
        if fmt == "xlsx":
            stem = f"{rfp.title} v{exp.version_no} compliance ({label})"
        if fmt == "commercial":
            stem = f"{rfp.title} v{exp.version_no} commercial ({label})"
    ext = "docx" if fmt == "commercial" else fmt
    audit.record(
        db,
        tenant_id=rfp.tenant_id,
        actor=principal,
        action="export.download",
        entity_type="export",
        entity_id=exp.id,
        business_domain_id=rfp.business_domain_id,
        after={"format": fmt, "version": exp.version_no},
        request_id=principal.request_id,
        ip_hash=principal.ip_hash,
    )
    db.commit()
    return data, ctype, f"{_safe_name(stem)}.{ext}"


def preview(db: Session, principal: Principal, storage: Storage, export_id: str) -> list[OutlineItem]:
    exp, _ = _get(db, principal, export_id)
    if exp.status != "ready" or not exp.docx_key:
        raise NotFound("Preview is available for finished Word exports.")
    with storage.open(exp.docx_key) as fh:
        return [OutlineItem.model_validate(x) for x in dt.outline(fh.read(), limit=600)]


def delete_export(db: Session, principal: Principal, export_id: str) -> None:
    exp, rfp = _get(db, principal, export_id)
    if not (principal.can("export_rfp") and (exp.created_by == principal.user_id or access.can_manage(principal, rfp))):
        raise Forbidden("Only the person who created this export or the RFP owner can delete it.", code="forbidden")
    exp.deleted_at, exp.deleted_by = _now(), principal.user_id
    _audit(db, principal, rfp, exp, "export.delete", before={"version": exp.version_no})
    db.commit()


def regenerate(db: Session, principal: Principal, settings: Settings, export_id: str, override: Any | None) -> Export:
    exp, rfp = _get(db, principal, export_id)
    if (exp.options or {}).get("mode") == "master_toc":
        from yrfp.outline import service as outline_service
        from yrfp.outline.schemas import OutlineExportIn

        reason = getattr(override, "reason", None) if override is not None else None
        return outline_service.create_export(
            db,
            principal,
            settings,
            rfp.id,
            OutlineExportIn(
                variant=exp.options.get("variant", "internal"),
                include_pdf=bool(exp.options.get("includePdf")),
                generate=bool(exp.options.get("generate")),
                override_reason=reason,
            ),
        )
    template_id = None
    if exp.kind == "proposal" and exp.template_id:
        old = db.get(ExportTemplate, exp.template_id)
        active = None
        if old is not None:
            active = db.execute(
                select(ExportTemplate).where(
                    ExportTemplate.family_id == old.family_id, ExportTemplate.is_active.is_(True)
                )
            ).scalar_one_or_none()
        chosen = active or old
        template_id = str(chosen.id) if chosen is not None else None
    body = ExportIn(
        kind=exp.kind,
        template_id=template_id,
        file_id=str(exp.source_file_id) if exp.source_file_id else None,
        include_pdf=bool(exp.options.get("includePdf")),
        include_compliance=exp.options.get("includeCompliance"),
        include_requirement_text=exp.options.get("includeRequirementText"),
        values={k: v for k, v in (exp.values or {}).items() if isinstance(v, str)},
        override=override,
    )
    return create_export(db, principal, settings, rfp.id, body)


def publish(
    db: Session, principal: Principal, settings: Settings, storage: Storage, export_id: str, name: str | None
) -> LibraryItem:
    exp, rfp = _get(db, principal, export_id)
    access.require_not_archived(rfp)
    if not (access.can_manage(principal, rfp) or principal.can("manage_library")):
        raise Forbidden(
            "Only the RFP owner, an RFP manager or a library curator can publish to the library.",
            code="cannot_publish",
        )
    if exp.status != "ready" or not exp.docx_key:
        raise Conflict("Only a finished Word export can be published.", code="not_ready")
    if exp.published_item_id:
        raise Conflict("This export is already in the library.", code="already_published")
    candidates = [d for d in [rfp.business_domain_id, *ptypes.rfp_domain_ids(db, rfp)] if principal.has_domain(d)]
    if not candidates:
        raise Forbidden("You are not a member of this RFP's business domains.", code="domain_not_allowed")
    domain_id = candidates[0]
    with storage.open(exp.docx_key) as fh:
        data = fh.read()
    status, _ = scanner.scan(io.BytesIO(data), settings)
    key = new_key("library/exports")
    storage.put(key, io.BytesIO(data))
    filename = f"{_safe_name(name or rfp.title)} v{exp.version_no}.docx"
    item = LibraryItem(
        tenant_id=rfp.tenant_id,
        business_domain_id=domain_id,
        name=(name or f"{rfp.title} — proposal v{exp.version_no}")[:300],
        kind="document",
        source="rfp_publish",
        folder=f"Published proposals/{rfp.title[:200]}",
        filename=filename,
        file_type="docx",
        content_type=DOCX_TYPE,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        storage_key=key,
        scan_status=status,
        source_rfp_id=rfp.id,
        created_by=principal.user_id,
        notes=f"Published from RFP '{rfp.title}', export v{exp.version_no} ({exp.template_name or 'template'}).",
    )
    db.add(item)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("This exact document is already in the library for this domain.", code="duplicate") from exc
    item.root_id = item.id
    from yrfp.drafting import service as drafting

    for pt in drafting.type_codes(db, rfp, domain_id):
        db.add(LibraryItemProposalType(item_id=item.id, proposal_type_id=pt.id, source="human"))
    exp.published_item_id = item.id
    _audit(db, principal, rfp, exp, "library.publish_export", after={"item": str(item.id), "version": exp.version_no})
    db.commit()
    from yrfp.summary import processing

    processing.schedule_library_index(db, tenant_id=rfp.tenant_id, item_id=item.id, user_id=principal.user_id)
    fresh = db.get(LibraryItem, item.id)
    assert fresh is not None
    return fresh
