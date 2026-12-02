"""Export template management (Settings → Export Templates; ``manage_templates``, Admin by default).

Upload → deterministic analysis (manifest proposal, status ``needs_review``) → optional AI guidance (light tier, only
for sections nobody edited) → an Admin reviews the manifest and **Save & Accept** (status ``ready``; the first
accepted version of a template becomes active). A new file for the same template is a new version (same
``family_id``); it copies the manual edits of the previous version where headings / tokens match and must be
accepted and activated before exports use it. One default per domain. Templates are archived, never deleted.
"""

from __future__ import annotations

import hashlib
import io
import json
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from yrfp.audit import service as audit
from yrfp.auth.principal import Principal
from yrfp.core.config import Settings
from yrfp.core.errors import AppError, Conflict, Forbidden, NotFound, PreconditionFailed
from yrfp.export import analysis as an
from yrfp.export import docx_tools as dt
from yrfp.export.schemas import (
    DomainRef,
    ManifestIn,
    ManifestOut,
    OutlineItem,
    TemplateIn,
    TemplateOut,
    TemplatePatch,
    TemplatePlaceholderOut,
    TemplateSectionOut,
    TemplateSettings,
)
from yrfp.files import scanner
from yrfp.files.storage import Storage, new_key
from yrfp.files.validation import UploadRejected, detect, safe_filename
from yrfp.models import BusinessDomain, User
from yrfp.models.export import BINDINGS, ExportTemplate, TemplatePlaceholder, TemplateSection
from yrfp.models.requirements import SECTION_TYPES
from yrfp.rfps.schemas import UserBrief

MAX_TEMPLATE_BYTES = 25 * 1024 * 1024
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _now() -> datetime:
    return datetime.now(UTC)


def _uuid(value: str, what: str = "id") -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise AppError(f"Invalid {what}.", code="invalid_id") from exc


def require_manager(principal: Principal) -> None:
    if not principal.can("manage_templates"):
        raise Forbidden("Only template managers (Admin by default) can manage export templates.", code="forbidden")


def _domain_by_code(db: Session, principal: Principal, code: str) -> BusinessDomain:
    d = db.execute(
        select(BusinessDomain).where(
            BusinessDomain.tenant_id == principal.tenant_id, BusinessDomain.code == code.strip().upper()
        )
    ).scalar_one_or_none()
    if d is None or not d.is_active:
        raise AppError("Unknown business domain.", code="unknown_domain")
    if not principal.has_domain(d.id):
        raise Forbidden("You are not a member of this business domain.", code="domain_not_allowed")
    return d


def _check_types(db: Session, principal: Principal, codes: Iterable[str]) -> list[str]:
    from yrfp.rfps import proposal_types as ptypes

    return [pt.code for pt, _ in ptypes.resolve_codes(db, principal, codes)]


def visible(principal: Principal) -> Any:
    """SQL filter: templates of the caller's domains plus SHARED ones (never another tenant's)."""
    return (ExportTemplate.tenant_id == principal.tenant_id) & (
        principal.domain_filter(ExportTemplate.business_domain_id) | ExportTemplate.is_shared.is_(True)
    )


def get_template(db: Session, principal: Principal, template_id: uuid.UUID | str) -> ExportTemplate:
    tid = template_id if isinstance(template_id, uuid.UUID) else _uuid(template_id, "template id")
    t = db.execute(select(ExportTemplate).where(ExportTemplate.id == tid, visible(principal))).scalar_one_or_none()
    if t is None:
        raise NotFound("Template not found.")
    return t


def _users(db: Session, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, UserBrief]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    rows = db.execute(select(User).where(User.id.in_(wanted))).scalars()
    return {u.id: UserBrief(id=str(u.id), display_name=u.display_name, email=u.email) for u in rows}


def template_outs(db: Session, principal: Principal, items: list[ExportTemplate]) -> list[TemplateOut]:
    if not items:
        return []
    ids = [t.id for t in items]
    sec_counts = dict(
        db.execute(
            select(TemplateSection.template_id, func.count())
            .where(TemplateSection.template_id.in_(ids))
            .group_by(TemplateSection.template_id)
        ).all()
    )
    ph_counts = dict(
        db.execute(
            select(TemplatePlaceholder.template_id, func.count())
            .where(TemplatePlaceholder.template_id.in_(ids))
            .group_by(TemplatePlaceholder.template_id)
        ).all()
    )
    domains = {
        d.id: d
        for d in db.execute(
            select(BusinessDomain).where(BusinessDomain.id.in_({t.business_domain_id for t in items}))
        ).scalars()
    }
    users = _users(db, [u for t in items for u in (t.created_by, t.accepted_by)])
    manager = principal.can("manage_templates")
    out = []
    for t in items:
        d = domains[t.business_domain_id]
        out.append(
            TemplateOut(
                id=str(t.id),
                family_id=str(t.family_id),
                version_no=t.version_no,
                name=t.name,
                description=t.description,
                domain=DomainRef(id=str(d.id), code=d.code, name=d.name),
                is_shared=t.is_shared,
                proposal_type_codes=list(t.proposal_type_codes or []),
                filename=t.filename,
                size_bytes=t.size_bytes,
                sha256=t.sha256,
                status=t.status,
                analysis_error=t.analysis_error,
                archetype=t.archetype,
                sections=int(sec_counts.get(t.id, 0)),
                placeholders=int(ph_counts.get(t.id, 0)),
                warnings=list(t.warnings or []),
                is_active=t.is_active,
                is_default=t.is_default,
                created_at=t.created_at,
                created_by=users.get(t.created_by),
                accepted_at=t.accepted_at,
                accepted_by=users.get(t.accepted_by) if t.accepted_by else None,
                archived_at=t.archived_at,
                version=t.version,
                can_manage=manager and principal.has_domain(t.business_domain_id),
            )
        )
    return out


def list_templates(
    db: Session, principal: Principal, *, include_archived: bool = False, all_versions: bool = False
) -> list[TemplateOut]:
    q = select(ExportTemplate).where(visible(principal))
    if not include_archived:
        q = q.where(ExportTemplate.archived_at.is_(None))
    rows = list(db.execute(q.order_by(ExportTemplate.name, ExportTemplate.version_no.desc())).scalars())
    if not all_versions:
        # One row per template: the active version, else the newest.
        best: dict[uuid.UUID, ExportTemplate] = {}
        for t in rows:
            cur = best.get(t.family_id)
            if cur is None or (t.is_active and not cur.is_active):
                best[t.family_id] = t
        rows = sorted(best.values(), key=lambda t: t.name.lower())
    return template_outs(db, principal, rows)


def versions(db: Session, principal: Principal, template_id: str) -> list[TemplateOut]:
    t = get_template(db, principal, template_id)
    rows = list(
        db.execute(
            select(ExportTemplate)
            .where(ExportTemplate.family_id == t.family_id, visible(principal))
            .order_by(ExportTemplate.version_no.desc())
        ).scalars()
    )
    return template_outs(db, principal, rows)


# ------------------------------------------------------------------------------------------------ upload


def _read_upload(settings: Settings, filename: str, data: bytes) -> tuple[str, str]:
    name = safe_filename(filename)
    if not data:
        raise UploadRejected("The file is empty.")
    if len(data) > MAX_TEMPLATE_BYTES:
        raise UploadRejected(f"Templates are limited to {MAX_TEMPLATE_BYTES // (1024 * 1024)} MB.")
    kind = detect(name, io.BytesIO(data))
    if kind.file_type != "docx":
        raise UploadRejected("Export templates must be Word documents (.docx). Macro-enabled files are refused.")
    status, detail = scanner.scan(io.BytesIO(data), settings)
    if status == "infected":
        raise UploadRejected(f"The file was rejected by the malware scanner ({detail}).")
    if status == "failed":
        raise UploadRejected("The malware scanner could not check the file. Try again later.")
    return name, hashlib.sha256(data).hexdigest()


def _apply_analysis(db: Session, t: ExportTemplate, data: bytes, previous: ExportTemplate | None) -> None:
    """Replace the manifest with a fresh analysis, keeping human edits of ``previous`` (same template or version)."""
    old_sections: dict[str, TemplateSection] = {}
    old_ph: dict[str, TemplatePlaceholder] = {}
    old_strip: dict[str, bool] = {}
    if previous is not None:
        for s in db.execute(select(TemplateSection).where(TemplateSection.template_id == previous.id)).scalars():
            old_sections.setdefault(" ".join(s.heading_text.lower().split()), s)
        for ph in db.execute(
            select(TemplatePlaceholder).where(TemplatePlaceholder.template_id == previous.id)
        ).scalars():
            old_ph[ph.token] = ph
        old_strip = {b["text"]: bool(b.get("strip", True)) for b in (previous.boilerplate or [])}
        t.settings = dict(previous.settings or {})
    try:
        result = an.analyse(data, int((t.settings or {}).get("depth") or 1))
    except an.TemplateUnsupported as exc:
        t.status, t.analysis_error = "unsupported", str(exc)
        t.analysed_at = _now()
        return
    if t.id is not None:
        db.execute(delete(TemplateSection).where(TemplateSection.template_id == t.id))
        db.execute(delete(TemplatePlaceholder).where(TemplatePlaceholder.template_id == t.id))
        db.flush()
    kept = 0
    for sp in result.sections:
        old = old_sections.get(" ".join(sp.heading_text.lower().split()))
        row = TemplateSection(
            template_id=t.id,
            ordinal=sp.ordinal,
            heading_text=sp.heading_text,
            heading_level=sp.heading_level,
            style_name=sp.style_name,
            body_chars=sp.body_chars,
            subheadings=sp.subheadings,
            guidance=sp.guidance,
            guidance_source="title",
            fill_mode=sp.fill_mode,
            is_optional=sp.is_optional,
            is_excluded=False,
            requirement_types=sp.requirement_types,
            edited=False,
        )
        if old is not None and (old.edited or old.guidance_source != "title"):
            row.guidance, row.guidance_source = old.guidance, old.guidance_source
            row.fill_mode, row.is_optional, row.is_excluded = old.fill_mode, old.is_optional, old.is_excluded
            row.requirement_types, row.edited = list(old.requirement_types or []), old.edited
            kept += 1
        db.add(row)
    for pp in result.placeholders:
        prev = old_ph.get(pp.token)
        db.add(
            TemplatePlaceholder(
                template_id=t.id,
                token=pp.token,
                label=pp.label,
                binding=prev.binding if prev and prev.edited else pp.binding,
                constant_value=prev.constant_value if prev and prev.edited else None,
                occurrences=pp.occurrences,
                edited=bool(prev and prev.edited),
            )
        )
    t.boilerplate = [dict(b, strip=old_strip.get(b["text"], b["strip"])) for b in result.boilerplate]
    t.styles = result.styles
    t.archetype = result.archetype
    t.warnings = result.warnings + ([f"{kept} chapter setting(s) kept from the previous analysis."] if kept else [])
    t.status = "needs_review"
    t.analysis_error = None
    t.analysed_at = _now()


def upload(
    db: Session,
    principal: Principal,
    settings: Settings,
    storage: Storage,
    meta: TemplateIn,
    filename: str,
    data: bytes,
) -> ExportTemplate:
    require_manager(principal)
    domain = _domain_by_code(db, principal, meta.business_domain)
    if meta.is_shared and not principal.can("share_library_content"):
        raise Forbidden("Only Admins can mark a template as shared between domains.", code="cannot_share")
    codes = _check_types(db, principal, meta.proposal_type_codes)
    name, sha = _read_upload(settings, filename, data)
    key = new_key(f"templates/{domain.code.lower()}")
    storage.put(key, io.BytesIO(data))
    tid = uuid.uuid4()
    t = ExportTemplate(
        id=tid,
        tenant_id=principal.tenant_id,
        business_domain_id=domain.id,
        is_shared=meta.is_shared,
        family_id=tid,
        version_no=1,
        name=meta.name.strip(),
        description=meta.description,
        proposal_type_codes=codes,
        filename=name,
        size_bytes=len(data),
        sha256=sha,
        storage_key=key,
        status="needs_review",
        settings=TemplateSettings(depth=meta.depth).model_dump(by_alias=True),
        created_by=principal.user_id,
    )
    db.add(t)
    db.flush()
    _apply_analysis(db, t, data, None)
    _audit(db, principal, t, "export_template.upload", after={"name": t.name, "sha256": sha, "shared": t.is_shared})
    db.commit()
    return t


def upload_version(
    db: Session,
    principal: Principal,
    settings: Settings,
    storage: Storage,
    template_id: str,
    filename: str,
    data: bytes,
) -> ExportTemplate:
    require_manager(principal)
    base = get_template(db, principal, template_id)
    _require_domain(principal, base)
    if base.archived_at is not None:
        raise Conflict("This template is archived. Restore it before adding a version.", code="archived")
    latest = db.execute(
        select(ExportTemplate)
        .where(ExportTemplate.family_id == base.family_id)
        .order_by(ExportTemplate.version_no.desc())
        .limit(1)
    ).scalar_one()
    name, sha = _read_upload(settings, filename, data)
    if sha == latest.sha256:
        raise UploadRejected("This file is identical to the latest version.")
    key = new_key(f"templates/v{latest.version_no + 1}")
    storage.put(key, io.BytesIO(data))
    t = ExportTemplate(
        id=uuid.uuid4(),
        tenant_id=base.tenant_id,
        business_domain_id=base.business_domain_id,
        is_shared=base.is_shared,
        family_id=base.family_id,
        version_no=latest.version_no + 1,
        supersedes_id=latest.id,
        name=base.name,
        description=base.description,
        proposal_type_codes=list(base.proposal_type_codes or []),
        filename=name,
        size_bytes=len(data),
        sha256=sha,
        storage_key=key,
        status="needs_review",
        settings=dict(latest.settings or {}),
        created_by=principal.user_id,
    )
    db.add(t)
    db.flush()
    _apply_analysis(db, t, data, latest)
    _audit(db, principal, t, "export_template.new_version", after={"version": t.version_no, "sha256": sha})
    db.commit()
    return t


def reanalyse(db: Session, principal: Principal, storage: Storage, template_id: str) -> ExportTemplate:
    require_manager(principal)
    t = get_template(db, principal, template_id)
    _require_domain(principal, t)
    data = read_file(storage, t)
    # Analyse against a detached copy of the current manifest so human edits are kept.
    _apply_analysis(db, t, data, t)
    t.accepted_at, t.accepted_by = None, None
    t.version += 1
    t.updated_by = principal.user_id
    _audit(db, principal, t, "export_template.reanalyse", after={"status": t.status})
    db.commit()
    return t


def read_file(storage: Storage, t: ExportTemplate) -> bytes:
    with storage.open(t.storage_key) as fh:
        return fh.read()


def _require_domain(principal: Principal, t: ExportTemplate) -> None:
    if not principal.has_domain(t.business_domain_id):
        raise Forbidden("This template belongs to a domain you are not a member of.", code="domain_not_allowed")


def _audit(db: Session, principal: Principal, t: ExportTemplate, action: str, **kw: Any) -> None:
    audit.record(
        db,
        tenant_id=t.tenant_id,
        actor=principal,
        action=action,
        entity_type="export_template",
        entity_id=t.id,
        business_domain_id=t.business_domain_id,
        request_id=principal.request_id,
        ip_hash=principal.ip_hash,
        **kw,
    )


# ------------------------------------------------------------------------------------------------ manifest


def manifest(db: Session, principal: Principal, template_id: str) -> ManifestOut:
    t = get_template(db, principal, template_id)
    sections = list(
        db.execute(
            select(TemplateSection).where(TemplateSection.template_id == t.id).order_by(TemplateSection.ordinal)
        ).scalars()
    )
    phs = list(
        db.execute(
            select(TemplatePlaceholder)
            .where(TemplatePlaceholder.template_id == t.id)
            .order_by(TemplatePlaceholder.token)
        ).scalars()
    )
    return ManifestOut(
        template=template_outs(db, principal, [t])[0],
        sections=[
            TemplateSectionOut(
                id=str(s.id),
                ordinal=s.ordinal,
                heading_text=s.heading_text,
                heading_level=s.heading_level,
                style_name=s.style_name,
                body_chars=s.body_chars,
                subheadings=list(s.subheadings or []),
                guidance=s.guidance,
                guidance_source=s.guidance_source,
                fill_mode=s.fill_mode,
                is_optional=s.is_optional,
                is_excluded=s.is_excluded,
                requirement_types=list(s.requirement_types or []),
                edited=s.edited,
            )
            for s in sections
        ],
        placeholders=[
            TemplatePlaceholderOut(
                id=str(p.id),
                token=p.token,
                label=p.label,
                binding=p.binding,
                constant_value=p.constant_value,
                occurrences=p.occurrences,
            )
            for p in phs
        ],
        boilerplate=list(t.boilerplate or []),
        settings=TemplateSettings.model_validate(t.settings or {}),
        bindings=BINDINGS,
        requirement_types=list(SECTION_TYPES),
        styles=dict(t.styles or {}),
    )


def update_manifest(
    db: Session, principal: Principal, template_id: str, body: ManifestIn, storage: Storage | None = None
) -> ExportTemplate:
    require_manager(principal)
    t = get_template(db, principal, template_id)
    _require_domain(principal, t)
    if t.version != body.version:
        raise PreconditionFailed()
    if t.status in ("unsupported", "failed"):
        raise Conflict("This template could not be analysed; upload a corrected file.", code="template_unusable")
    sections = {
        str(s.id): s for s in db.execute(select(TemplateSection).where(TemplateSection.template_id == t.id)).scalars()
    }
    before = {"status": t.status}
    for e in body.sections:
        s = sections.get(e.id)
        if s is None:
            raise AppError("Unknown chapter in the manifest.", code="unknown_section")
        if e.guidance is not None and e.guidance.strip() != s.guidance:
            s.guidance, s.guidance_source = e.guidance.strip(), "human"
        if e.fill_mode is not None:
            s.fill_mode = e.fill_mode
        if e.is_optional is not None:
            s.is_optional = e.is_optional
        if e.is_excluded is not None:
            s.is_excluded = e.is_excluded
        if e.requirement_types is not None:
            bad = set(e.requirement_types) - set(SECTION_TYPES)
            if bad:
                raise AppError(f"Unknown requirement type(s): {', '.join(sorted(bad))}.", code="unknown_type")
            s.requirement_types = sorted(set(e.requirement_types))
        s.edited = True
    if sum(1 for s in sections.values() if s.fill_mode == "responses" and not s.is_excluded) > 1:
        raise AppError("Only one chapter can hold the requirement responses.", code="several_response_chapters")
    phs = {
        str(p.id): p
        for p in db.execute(select(TemplatePlaceholder).where(TemplatePlaceholder.template_id == t.id)).scalars()
    }
    for pe in body.placeholders:
        p = phs.get(pe.id)
        if p is None:
            raise AppError("Unknown placeholder in the manifest.", code="unknown_placeholder")
        if pe.binding == "constant" and not (pe.constant_value or "").strip():
            raise AppError(f"Enter the fixed text for {p.token}.", code="constant_missing")
        p.binding = pe.binding
        p.constant_value = (pe.constant_value or "").strip() or None if pe.binding == "constant" else None
        p.edited = True
    if body.boilerplate is not None:
        known = {b["text"]: b for b in (t.boilerplate or [])}
        new = []
        for b in body.boilerplate:
            item = dict(known.get(b.text) or {"text": b.text, "reason": b.reason or "Added by template manager"})
            item["strip"] = b.strip
            new.append(item)
        t.boilerplate = new
    if body.settings is not None:
        old_depth = int((t.settings or {}).get("depth") or 1)
        t.settings = body.settings.model_dump(by_alias=True)
        if body.settings.depth != old_depth and storage is not None:
            # Different chapter depth = different manifest units: analyse again, keeping edits by heading.
            db.flush()
            _apply_analysis(db, t, read_file(storage, t), t)
            body = body.model_copy(update={"accept": False})
    if body.accept:
        t.status = "ready"
        t.accepted_at, t.accepted_by = _now(), principal.user_id
        has_active = db.execute(
            select(func.count())
            .select_from(ExportTemplate)
            .where(
                ExportTemplate.family_id == t.family_id,
                ExportTemplate.is_active.is_(True),
                ExportTemplate.id != t.id,
            )
        ).scalar_one()
        if not has_active:
            t.is_active = True
    t.version += 1
    t.updated_by = principal.user_id
    _audit(
        db,
        principal,
        t,
        "export_template.accept" if body.accept else "export_template.manifest_update",
        before=before,
        after={"status": t.status, "sections": len(body.sections), "placeholders": len(body.placeholders)},
    )
    db.commit()
    return t


def patch(db: Session, principal: Principal, template_id: str, body: TemplatePatch) -> ExportTemplate:
    require_manager(principal)
    t = get_template(db, principal, template_id)
    _require_domain(principal, t)
    family = list(db.execute(select(ExportTemplate).where(ExportTemplate.family_id == t.family_id)).scalars())
    before = {"name": t.name, "shared": t.is_shared, "types": list(t.proposal_type_codes or [])}
    if body.is_shared is not None and body.is_shared != t.is_shared and not principal.can("share_library_content"):
        raise Forbidden("Only Admins can change whether a template is shared.", code="cannot_share")
    codes = _check_types(db, principal, body.proposal_type_codes) if body.proposal_type_codes is not None else None
    for v in family:  # name, description, sharing and types apply to every version
        if body.name is not None:
            v.name = body.name.strip()
        if body.description is not None:
            v.description = body.description
        if body.is_shared is not None:
            v.is_shared = body.is_shared
        if codes is not None:
            v.proposal_type_codes = codes
        v.updated_by = principal.user_id
    t.version += 1
    after = {"name": t.name, "shared": t.is_shared, "types": list(t.proposal_type_codes or [])}
    _audit(db, principal, t, "export_template.update", before=before, after=after)
    db.commit()
    return t


def activate(db: Session, principal: Principal, template_id: str) -> ExportTemplate:
    require_manager(principal)
    t = get_template(db, principal, template_id)
    _require_domain(principal, t)
    if t.status != "ready":
        raise Conflict("Review and accept the manifest before activating this version.", code="not_ready")
    if t.archived_at is not None:
        raise Conflict("This template is archived.", code="archived")
    was_default = bool(
        db.execute(
            select(func.count())
            .select_from(ExportTemplate)
            .where(ExportTemplate.family_id == t.family_id, ExportTemplate.is_default.is_(True))
        ).scalar_one()
    )
    db.execute(
        update(ExportTemplate)
        .where(ExportTemplate.family_id == t.family_id, ExportTemplate.id != t.id)
        .values(is_active=False, is_default=False)
    )
    db.flush()
    t.is_active = True
    t.is_default = t.is_default or was_default
    t.version += 1
    _audit(db, principal, t, "export_template.activate", after={"version": t.version_no})
    db.commit()
    return t


def set_default(db: Session, principal: Principal, template_id: str, default: bool) -> ExportTemplate:
    require_manager(principal)
    t = get_template(db, principal, template_id)
    _require_domain(principal, t)
    if default and (not t.is_active or t.status != "ready" or t.archived_at is not None):
        raise Conflict("Only an active, accepted template can be the default.", code="not_ready")
    if default:
        db.execute(
            update(ExportTemplate)
            .where(
                ExportTemplate.tenant_id == t.tenant_id,
                ExportTemplate.business_domain_id == t.business_domain_id,
                ExportTemplate.id != t.id,
            )
            .values(is_default=False)
        )
        db.flush()
    t.is_default = default
    t.version += 1
    _audit(db, principal, t, "export_template.set_default", after={"default": default})
    db.commit()
    return t


def archive(db: Session, principal: Principal, template_id: str, archived: bool) -> ExportTemplate:
    require_manager(principal)
    t = get_template(db, principal, template_id)
    _require_domain(principal, t)
    family = list(db.execute(select(ExportTemplate).where(ExportTemplate.family_id == t.family_id)).scalars())
    for v in family:
        v.archived_at = _now() if archived else None
        v.archived_by = principal.user_id if archived else None
        if archived:
            v.is_default = False
    t.version += 1
    _audit(db, principal, t, "export_template.archive" if archived else "export_template.restore")
    db.commit()
    return t


def preview(db: Session, principal: Principal, storage: Storage, template_id: str) -> list[OutlineItem]:
    t = get_template(db, principal, template_id)
    return [OutlineItem.model_validate(x) for x in dt.outline(read_file(storage, t), limit=300)]


def parse_meta(raw: str) -> TemplateIn:
    try:
        return TemplateIn.model_validate(json.loads(raw))
    except (ValueError, TypeError) as exc:
        raise AppError("Invalid template details.", code="invalid_payload") from exc
