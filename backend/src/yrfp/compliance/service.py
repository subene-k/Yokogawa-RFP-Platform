"""Compliance and evidence (Phase 6). All permission checks and all statistics are server-side and deterministic.

Rows are the RFP's requirement leaves (``node_role = requirement``). Per row:

* the latest **AI verdict** (advisory; *stale* once the current answer is not the one that was assessed);
* the **customer-facing statement** (code from the RFP's vocabulary, remark, cost / schedule impact);
* the **verification** by a reviewer - never by the person who set the code; a verification counts only for the
  answer version that was verified, so a changed answer shows as pending again (M08 acceptance);
* **evidence** links and whether evidence is required.

Score (Emplay formula, BR-062): (fully + 0.5 * partially) / assessable * 100, where assessable = fully + partially +
non-compliant + missing among non-skipped, assessed rows ("requires manual check" and "not applicable" are left out).
"""

from __future__ import annotations

import io
import uuid
from collections import Counter
from collections.abc import Iterable
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from yrfp.audit import service as audit
from yrfp.auth.principal import Principal
from yrfp.compliance import vocab as V
from yrfp.compliance.schemas import (
    CanonicalOut,
    ComplianceOut,
    ComplianceRowOut,
    ComplianceStats,
    EvidenceOut,
    EvidenceSummary,
    EvidenceSummaryRow,
    GateOut,
    RowCapabilities,
    RowPatch,
    RunOut,
    SectionComplianceOut,
    SectionEvidenceOut,
    VerdictOut,
    VerifyIn,
    VocabularyCode,
    VocabularyIn,
    VocabularyOut,
    VocabularyPatch,
)
from yrfp.core.config import Settings
from yrfp.core.db import utcnow
from yrfp.core.errors import AppError, Conflict, Forbidden, NotFound
from yrfp.files import scanner
from yrfp.files.storage import Storage, new_key
from yrfp.files.validation import UploadRejected, safe_filename
from yrfp.library.service import LIBRARY_TYPES, detect_library
from yrfp.models import (
    BusinessDomain,
    ComplianceRow,
    ComplianceRun,
    ComplianceVerdict,
    ComplianceVocabulary,
    LibraryItem,
    ResponseCitation,
    Rfp,
    RfpCompliance,
    Section,
    SectionAssignee,
    SectionEvidence,
    SectionResponse,
)
from yrfp.models.compliance import CANONICAL_STATUSES
from yrfp.rfps import access
from yrfp.rfps import proposal_types as ptypes
from yrfp.rfps.files import _sha256, _size
from yrfp.rfps.schemas import UserBrief

EXCERPT_CHARS = 400


class Unprocessable(AppError):
    status_code = 422


def _uuid(value: str | None, what: str = "id") -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise AppError(f"Invalid {what}.", code="invalid_id") from exc


def _users(db: Session, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, UserBrief]:
    from yrfp.requirements.service import _users as users

    return users(db, ids)


def _audit(db: Session, principal: Principal, rfp: Rfp, action: str, entity_id: uuid.UUID, **kw: Any) -> None:
    audit.record(
        db,
        tenant_id=rfp.tenant_id,
        actor=principal,
        action=action,
        entity_type=kw.pop("entity_type", "section"),
        entity_id=entity_id,
        business_domain_id=rfp.business_domain_id,
        request_id=principal.request_id,
        ip_hash=principal.ip_hash,
        **kw,
    )


# ---------------------------------------------------------------------------------------------- loading


def requirement_sections(db: Session, rfp_id: uuid.UUID) -> list[Section]:
    from yrfp.requirements.service import _ordered

    rows = list(db.execute(select(Section).where(Section.rfp_id == rfp_id, Section.deleted_at.is_(None))).scalars())
    return [s for s in _ordered(rows) if s.node_kind == "leaf" and s.node_role == "requirement"]


def _section(db: Session, principal: Principal, section_id: uuid.UUID) -> tuple[Section, Rfp]:
    s = db.execute(select(Section).where(Section.id == section_id, Section.deleted_at.is_(None))).scalar_one_or_none()
    if s is None:
        raise NotFound()
    rfp = access.get_visible_rfp(db, principal, s.rfp_id)
    return s, rfp


def current_responses(db: Session, section_ids: list[uuid.UUID]) -> dict[uuid.UUID, SectionResponse]:
    if not section_ids:
        return {}
    rows = db.execute(
        select(SectionResponse).where(SectionResponse.section_id.in_(section_ids), SectionResponse.is_current.is_(True))
    ).scalars()
    return {r.section_id: r for r in rows}


def latest_verdicts(db: Session, section_ids: list[uuid.UUID]) -> dict[uuid.UUID, ComplianceVerdict]:
    if not section_ids:
        return {}
    ranked = (
        select(
            ComplianceVerdict.id,
            func.row_number()
            .over(
                partition_by=ComplianceVerdict.section_id,
                order_by=(ComplianceVerdict.assessed_at.desc(), ComplianceVerdict.id.desc()),
            )
            .label("rn"),
        )
        .where(ComplianceVerdict.section_id.in_(section_ids))
        .subquery()
    )
    rows = db.execute(
        select(ComplianceVerdict).join(ranked, ranked.c.id == ComplianceVerdict.id).where(ranked.c.rn == 1)
    ).scalars()
    return {v.section_id: v for v in rows}


def _rows(db: Session, section_ids: list[uuid.UUID]) -> dict[uuid.UUID, ComplianceRow]:
    if not section_ids:
        return {}
    return {
        r.section_id: r
        for r in db.execute(select(ComplianceRow).where(ComplianceRow.section_id.in_(section_ids))).scalars()
    }


def evidence_counts(db: Session, section_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not section_ids:
        return {}
    rows = db.execute(
        select(SectionEvidence.section_id, func.count())
        .where(SectionEvidence.section_id.in_(section_ids), SectionEvidence.removed_at.is_(None))
        .group_by(SectionEvidence.section_id)
    ).all()
    return {sid: int(n) for sid, n in rows}


def citation_counts(db: Session, response_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not response_ids:
        return {}
    rows = db.execute(
        select(ResponseCitation.response_id, func.count())
        .where(ResponseCitation.response_id.in_(response_ids))
        .group_by(ResponseCitation.response_id)
    ).all()
    return {rid: int(n) for rid, n in rows}


def evidence_required(s: Section) -> bool:
    if s.evidence_required is not None:
        return bool(s.evidence_required)
    return s.response_format == "upload" or s.section_type == "evidence"


# ---------------------------------------------------------------------------------------------- vocabularies


def _domain_codes(db: Session, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = [i for i in set(ids) if i]
    if not wanted:
        return {}
    return dict(db.execute(select(BusinessDomain.id, BusinessDomain.code).where(BusinessDomain.id.in_(wanted))).all())


def vocab_out(v: ComplianceVocabulary, domain_codes: dict[uuid.UUID, str]) -> VocabularyOut:
    return VocabularyOut(
        id=str(v.id),
        name=v.name,
        description=v.description,
        domain_code=domain_codes.get(v.business_domain_id) if v.business_domain_id else None,
        codes=[
            VocabularyCode(code=c["code"], label=c.get("label") or c["code"], canonical=c["canonical"])
            for c in V.codes(v)
        ],
        is_default=v.is_default,
        is_active=v.is_active,
        is_system=v.is_system,
    )


def _vocab_options(db: Session, rfp: Rfp) -> list[ComplianceVocabulary]:
    domains = ptypes.rfp_domain_ids(db, rfp)
    return list(
        db.execute(
            select(ComplianceVocabulary)
            .where(
                ComplianceVocabulary.tenant_id == rfp.tenant_id,
                ComplianceVocabulary.is_active.is_(True),
                (ComplianceVocabulary.business_domain_id.is_(None))
                | (ComplianceVocabulary.business_domain_id.in_(domains)),
            )
            .order_by(ComplianceVocabulary.is_system.desc(), ComplianceVocabulary.name)
        ).scalars()
    )


def rfp_vocabulary(db: Session, rfp: Rfp) -> ComplianceVocabulary:
    """The RFP's vocabulary; on first use the lead domain's default (created lazily, so older RFPs work too)."""
    link = db.get(RfpCompliance, rfp.id)
    if link is not None:
        v = db.get(ComplianceVocabulary, link.vocabulary_id)
        if v is not None:
            return v
    v = db.execute(
        select(ComplianceVocabulary).where(
            ComplianceVocabulary.tenant_id == rfp.tenant_id,
            ComplianceVocabulary.business_domain_id == rfp.business_domain_id,
            ComplianceVocabulary.is_default.is_(True),
            ComplianceVocabulary.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if v is None:
        options = _vocab_options(db, rfp)
        if not options:
            raise Conflict("No compliance vocabulary is set up for this business domain.", code="no_vocabulary")
        v = options[0]
    if link is None:
        db.add(RfpCompliance(rfp_id=rfp.id, vocabulary_id=v.id))
    else:
        link.vocabulary_id = v.id
    db.flush()
    return v


def list_vocabularies(db: Session, principal: Principal, include_inactive: bool = False) -> list[VocabularyOut]:
    stmt = select(ComplianceVocabulary).where(ComplianceVocabulary.tenant_id == principal.tenant_id)
    if not include_inactive:
        stmt = stmt.where(ComplianceVocabulary.is_active.is_(True))
    rows = list(db.execute(stmt.order_by(ComplianceVocabulary.is_system.desc(), ComplianceVocabulary.name)).scalars())
    codes = _domain_codes(db, [v.business_domain_id for v in rows])
    return [vocab_out(v, codes) for v in rows]


def _require_settings(principal: Principal) -> None:
    if not principal.can("manage_settings"):
        raise Forbidden(code="permission_denied", extra={"missing": ["manage_settings"]})


def _set_default(db: Session, v: ComplianceVocabulary) -> None:
    db.execute(
        update(ComplianceVocabulary)
        .where(
            ComplianceVocabulary.tenant_id == v.tenant_id,
            ComplianceVocabulary.id != v.id,
            ComplianceVocabulary.business_domain_id == v.business_domain_id
            if v.business_domain_id
            else ComplianceVocabulary.business_domain_id.is_(None),
        )
        .values(is_default=False)
    )
    v.is_default = True


def create_vocabulary(db: Session, principal: Principal, body: VocabularyIn) -> VocabularyOut:
    _require_settings(principal)
    domain_id = None
    if body.domain:
        d = db.execute(
            select(BusinessDomain).where(
                BusinessDomain.tenant_id == principal.tenant_id, BusinessDomain.code == body.domain
            )
        ).scalar_one_or_none()
        if d is None:
            raise AppError("Unknown business domain.", code="invalid_domain")
        domain_id = d.id
    try:
        codes = V.validate_codes([c.model_dump() for c in body.codes])
    except ValueError as exc:
        raise AppError(str(exc), code="invalid_vocabulary") from exc
    v = ComplianceVocabulary(
        tenant_id=principal.tenant_id,
        business_domain_id=domain_id,
        name=body.name.strip(),
        description=body.description,
        codes=codes,
        created_by=principal.user_id,
    )
    db.add(v)
    db.flush()
    if body.is_default:
        _set_default(db, v)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="compliance.vocabulary_created",
        entity_type="compliance_vocabulary",
        entity_id=v.id,
        business_domain_id=domain_id,
        after={"name": v.name, "codes": codes, "default": v.is_default},
    )
    db.commit()
    return vocab_out(v, _domain_codes(db, [domain_id]))


def update_vocabulary(db: Session, principal: Principal, vocab_id: uuid.UUID, body: VocabularyPatch) -> VocabularyOut:
    _require_settings(principal)
    v = db.get(ComplianceVocabulary, vocab_id)
    if v is None or v.tenant_id != principal.tenant_id:
        raise NotFound()
    before = {"name": v.name, "codes": v.codes, "default": v.is_default, "active": v.is_active}
    if body.name is not None:
        v.name = body.name.strip()
    if body.description is not None:
        v.description = body.description
    if body.codes is not None:
        try:
            new_codes = V.validate_codes([c.model_dump() for c in body.codes])
        except ValueError as exc:
            raise AppError(str(exc), code="invalid_vocabulary") from exc
        used: set[str] = {
            str(c)
            for c in db.execute(
                select(ComplianceRow.code).where(ComplianceRow.vocabulary_id == v.id, ComplianceRow.code.is_not(None))
            ).scalars()
        }
        missing = sorted(used - {c["code"] for c in new_codes})
        if missing:
            raise Conflict(
                f"Codes in use cannot be removed: {', '.join(missing)}. Deactivate the vocabulary instead.",
                code="vocabulary_code_in_use",
            )
        v.codes = new_codes
    if body.is_active is not None:
        if (
            not body.is_active
            and db.execute(select(RfpCompliance.rfp_id).where(RfpCompliance.vocabulary_id == v.id)).first()
        ):
            # Kept usable for the RFPs that already use it; only hidden from new choices.
            pass
        v.is_active = body.is_active
        if not v.is_active:
            v.is_default = False
    if body.is_default:
        if not v.is_active:
            raise Conflict("Activate the vocabulary before making it the default.", code="vocabulary_inactive")
        _set_default(db, v)
    elif body.is_default is False:
        v.is_default = False
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="compliance.vocabulary_updated",
        entity_type="compliance_vocabulary",
        entity_id=v.id,
        business_domain_id=v.business_domain_id,
        before=before,
        after={"name": v.name, "codes": v.codes, "default": v.is_default, "active": v.is_active},
    )
    db.commit()
    return vocab_out(v, _domain_codes(db, [v.business_domain_id]))


def set_rfp_vocabulary(db: Session, principal: Principal, rfp_id: uuid.UUID, vocab_id: uuid.UUID) -> None:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    access.require_not_archived(rfp)
    if not can_run(principal, rfp):
        raise Forbidden("Only the RFP owner or a compliance lead can change the vocabulary.", code="permission_denied")
    v = next((o for o in _vocab_options(db, rfp) if o.id == vocab_id), None)
    if v is None:
        raise AppError("This vocabulary cannot be used for this RFP.", code="invalid_vocabulary")
    old = rfp_vocabulary(db, rfp)
    db.get(RfpCompliance, rfp.id).vocabulary_id = v.id  # type: ignore[union-attr]
    # Statements are converted through the canonical status; codes with no counterpart keep their old vocabulary
    # and block the export until someone picks a new code (shown on the row).
    for row in db.execute(
        select(ComplianceRow).where(ComplianceRow.rfp_id == rfp.id, ComplianceRow.code.is_not(None))
    ).scalars():
        src = db.get(ComplianceVocabulary, row.vocabulary_id) if row.vocabulary_id else old
        new = V.convert(src or old, row.code, v)
        if new is not None:
            row.code, row.vocabulary_id = new, v.id
    _audit(
        db,
        principal,
        rfp,
        "compliance.vocabulary_changed",
        rfp.id,
        entity_type="rfp",
        before={"vocabulary": old.name},
        after={"vocabulary": v.name},
    )
    db.commit()


# ---------------------------------------------------------------------------------------------- permissions


def can_run(principal: Principal, rfp: Rfp) -> bool:
    return rfp.archived_at is None and (principal.can("run_compliance") or rfp.owner_user_id == principal.user_id)


def _roles(db: Session, section_ids: list[uuid.UUID], user_id: uuid.UUID) -> dict[uuid.UUID, set[str]]:
    out: dict[uuid.UUID, set[str]] = {}
    if not section_ids:
        return out
    for sid, role in db.execute(
        select(SectionAssignee.section_id, SectionAssignee.role).where(
            SectionAssignee.section_id.in_(section_ids), SectionAssignee.user_id == user_id
        )
    ).all():
        out.setdefault(sid, set()).add(role)
    return out


def _caps(principal: Principal, rfp: Rfp, roles: set[str], row: ComplianceRow | None, manage: bool) -> RowCapabilities:
    archived = rfp.archived_at is not None
    run = can_run(principal, rfp)
    editor = not archived and principal.can("edit_sections") and (manage or bool(roles & {"owner", "contributor"}))
    reviewer = manage or principal.can("approve_rfp") or bool(roles & {"owner", "reviewer"})
    verify = (
        not archived
        and principal.can("verify_compliance")
        and reviewer
        and row is not None
        and row.code is not None
        and row.set_by != principal.user_id
    )
    return RowCapabilities(can_edit=editor, can_verify=verify, can_skip=run, can_assess=run)


# ---------------------------------------------------------------------------------------------- rows and stats


def _verdict_out(v: ComplianceVerdict | None, current: SectionResponse | None) -> VerdictOut | None:
    if v is None:
        return None
    stale = (v.response_id or None) != (current.id if current else None)
    return VerdictOut(
        ai_status=v.ai_status,
        risk=v.risk,
        reason=v.reason,
        suggested_fix=v.suggested_fix,
        suggested_code=v.suggested_code,
        suggested_remark=v.suggested_remark,
        downgraded=v.downgraded,
        model=v.model,
        assessed_at=v.assessed_at,
        stale=stale,
    )


def effective_verification(row: ComplianceRow | None, current: SectionResponse | None) -> tuple[str, bool]:
    """(state, changed since verification): a verification only counts for the answer version it was given on."""
    if row is None:
        return "pending_verification", False
    if row.verification == "verified" and row.verified_response_id != (current.id if current else None):
        return "pending_verification", True
    return row.verification, False


def build_rows(db: Session, principal: Principal, rfp: Rfp, sections: list[Section]) -> list[ComplianceRowOut]:
    ids = [s.id for s in sections]
    currents = current_responses(db, ids)
    verdicts = latest_verdicts(db, ids)
    rows = _rows(db, ids)
    ev = evidence_counts(db, ids)
    roles = _roles(db, ids, principal.user_id)
    manage = access.can_manage(principal, rfp)
    vocabs = {
        v.id: v
        for v in db.execute(
            select(ComplianceVocabulary).where(ComplianceVocabulary.tenant_id == rfp.tenant_id)
        ).scalars()
    }
    users = _users(db, [x for r in rows.values() for x in (r.set_by, r.verified_by)])
    out: list[ComplianceRowOut] = []
    for s in sections:
        cur = currents.get(s.id)
        has = cur is not None and bool(cur.body_text.strip())
        row = rows.get(s.id)
        rv = vocabs.get(row.vocabulary_id) if row and row.vocabulary_id else None
        state, changed = effective_verification(row, cur)
        text = cur.body_text.strip() if cur else ""
        out.append(
            ComplianceRowOut(
                section_id=str(s.id),
                path=s.path,
                number=s.number,
                name=s.name,
                requirement_text=s.requirement_text,
                required_level=s.required_level,
                section_type=s.section_type,
                has_response=has,
                response_version=cur.version_no if cur else None,
                response_excerpt=(text[:EXCERPT_CHARS] + ("…" if len(text) > EXCERPT_CHARS else "")) if has else None,
                verdict=_verdict_out(verdicts.get(s.id), cur),
                skipped=bool(row and row.is_skipped),
                code=row.code if row else None,
                code_label=V.label_of(rv, row.code) if rv and row else None,
                canonical=V.canonical_of(rv, row.code) if rv and row else None,
                remark=row.remark if row else None,
                impact=row.impact if row else None,
                code_source=row.code_source if row else None,
                set_by=users.get(row.set_by) if row and row.set_by else None,
                set_at=row.set_at if row else None,
                verification=state,
                verified_by=users.get(row.verified_by)
                if row and row.verified_by and state != "pending_verification"
                else None,
                verified_at=row.verified_at if row and state != "pending_verification" else None,
                verification_comment=row.verification_comment if row else None,
                changed_since_verification=changed,
                evidence_required=evidence_required(s),
                evidence_count=ev.get(s.id, 0),
                capabilities=_caps(principal, rfp, roles.get(s.id, set()), row, manage),
            )
        )
    return out


def compute_stats(rows: list[ComplianceRowOut]) -> ComplianceStats:
    """Deterministic statistics (BR-062). Pure function of the rows, so it is easy to check by hand."""
    active = [r for r in rows if not r.skipped]
    status = Counter(r.verdict.ai_status for r in active if r.verdict)
    fully, partially = status["fully_compliant"], status["partially_compliant"]
    non, missing = status["non_compliant"], status["missing"]
    assessable = fully + partially + non + missing
    score = round((fully + 0.5 * partially) / assessable * 100, 1) if assessable else None
    verified = sum(1 for r in active if r.verification == "verified")
    rejected = sum(1 for r in active if r.verification == "rejected")
    with_code = [r for r in active if r.code]
    return ComplianceStats(
        total=len(rows),
        assessed=sum(1 for r in active if r.verdict),
        assessable=assessable,
        score=score,
        fully=fully,
        partially=partially,
        non_compliant=non,
        missing=missing,
        manual=status["requires_manual_check"],
        not_applicable=status["not_applicable"],
        not_assessed=sum(1 for r in active if not r.verdict),
        skipped=len(rows) - len(active),
        high_risk=sum(1 for r in active if r.verdict and r.verdict.risk == "high"),
        stale=sum(1 for r in active if r.verdict and r.verdict.stale),
        with_code=len(with_code),
        verified=verified,
        pending_verification=len(with_code) - verified - sum(1 for r in with_code if r.verification == "rejected"),
        rejected=rejected,
        missing_evidence=sum(1 for r in active if r.evidence_required and r.evidence_count == 0),
        codes=dict(Counter(r.code for r in with_code if r.code)),
    )


def gate(rows: list[ComplianceRowOut]) -> GateOut:
    unanswered = sum(1 for r in rows if not r.skipped and not r.has_response)
    return GateOut(ready=unanswered == 0 and any(not r.skipped for r in rows), unanswered=unanswered)


def run_out(r: ComplianceRun | None) -> RunOut | None:
    if r is None:
        return None
    return RunOut(
        id=str(r.id),
        status=r.status,
        scope=r.scope,
        total=len(r.section_ids),
        done=len(r.done_ids),
        failed=len(r.failed_ids),
        override_reason=r.override_reason,
        error=r.error,
        started_at=r.started_at,
        finished_at=r.finished_at,
    )


def latest_run(db: Session, rfp_id: uuid.UUID) -> ComplianceRun | None:
    return db.execute(
        select(ComplianceRun).where(ComplianceRun.rfp_id == rfp_id).order_by(ComplianceRun.started_at.desc()).limit(1)
    ).scalar_one_or_none()


def overview(db: Session, principal: Principal, rfp_id: uuid.UUID, ai_enabled: bool) -> ComplianceOut:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    v = rfp_vocabulary(db, rfp)
    db.commit()
    rows = build_rows(db, principal, rfp, requirement_sections(db, rfp.id))
    options = _vocab_options(db, rfp)
    dc = _domain_codes(db, [o.business_domain_id for o in [*options, v]])
    return ComplianceOut(
        rfp_id=str(rfp.id),
        vocabulary=vocab_out(v, dc),
        vocabularies=[vocab_out(o, dc) for o in options],
        canonical=[CanonicalOut(key=k, label=V.CANONICAL_LABELS[k]) for k in CANONICAL_STATUSES],
        gate=gate(rows),
        can_run=can_run(principal, rfp) and ai_enabled,
        can_override=principal.can("override_export_validation"),
        can_change_vocabulary=can_run(principal, rfp),
        ai_enabled=ai_enabled,
        run=run_out(latest_run(db, rfp.id)),
        stats=compute_stats(rows),
        rows=rows,
    )


def section_row(db: Session, principal: Principal, section_id: uuid.UUID, ai_enabled: bool) -> SectionComplianceOut:
    s, rfp = _section(db, principal, section_id)
    if s.node_kind != "leaf" or s.node_role != "requirement":
        raise NotFound()
    v = rfp_vocabulary(db, rfp)
    db.commit()
    run = latest_run(db, rfp.id)
    return SectionComplianceOut(
        row=build_rows(db, principal, rfp, [s])[0],
        vocabulary=vocab_out(v, _domain_codes(db, [v.business_domain_id])),
        ai_enabled=ai_enabled,
        running=run is not None and run.status == "running",
    )


# ---------------------------------------------------------------------------------------------- statements


def _row(db: Session, s: Section) -> ComplianceRow:
    row = db.get(ComplianceRow, s.id)
    if row is None:
        row = ComplianceRow(section_id=s.id, rfp_id=s.rfp_id)
        db.add(row)
        db.flush()
    return row


def update_row(db: Session, principal: Principal, section_id: uuid.UUID, body: RowPatch) -> ComplianceRowOut:
    s, rfp = _section(db, principal, section_id)
    if s.node_kind != "leaf" or s.node_role != "requirement":
        raise Conflict("Only requirements have a compliance statement.", code="not_a_requirement")
    access.require_not_archived(rfp)
    row = db.get(ComplianceRow, s.id)
    caps = _caps(
        principal, rfp, _roles(db, [s.id], principal.user_id).get(s.id, set()), row, access.can_manage(principal, rfp)
    )
    row = _row(db, s)
    before = {
        "code": row.code,
        "remark": row.remark,
        "impact": row.impact,
        "skipped": row.is_skipped,
        "verification": row.verification,
    }
    if body.skipped is not None and body.skipped != row.is_skipped:
        if not caps.can_skip:
            raise Forbidden("Only the RFP owner or a compliance lead can skip rows.", code="permission_denied")
        row.is_skipped = body.skipped
        row.skipped_by, row.skipped_at = (principal.user_id, utcnow()) if body.skipped else (None, None)
    statement_change = (
        body.accept_suggestion or body.clear_code or any(x is not None for x in (body.code, body.remark, body.impact))
    )
    if statement_change:
        if not caps.can_edit:
            raise Forbidden(
                "Only the section owner or a contributor can set the compliance statement.", code="not_assigned"
            )
        v = rfp_vocabulary(db, rfp)
        code, remark, source = body.code, body.remark, "human"
        if body.accept_suggestion:
            verdict = latest_verdicts(db, [s.id]).get(s.id)
            if verdict is None or not verdict.suggested_code:
                raise Conflict("There is no AI suggestion to accept.", code="no_suggestion")
            code = verdict.suggested_code
            remark = verdict.suggested_remark if remark is None else remark
            source = "ai"
        if body.clear_code:
            row.code = None
            row.vocabulary_id = None
        elif code is not None:
            if V.canonical_of(v, code) is None:
                raise AppError(f"{code!r} is not a code of the vocabulary {v.name!r}.", code="invalid_code")
            row.code, row.vocabulary_id, row.code_source = code, v.id, source
        if remark is not None:
            row.remark = remark.strip() or None
        if body.impact is not None:
            row.impact = body.impact.strip() or None
        row.set_by, row.set_at = principal.user_id, utcnow()
        # Any change to the statement needs a fresh verification (by someone else).
        row.verification, row.verified_by, row.verified_at, row.verified_response_id = (
            "pending_verification",
            None,
            None,
            None,
        )
    db.flush()
    _audit(
        db,
        principal,
        rfp,
        "compliance.row_updated",
        s.id,
        before=before,
        after={
            "code": row.code,
            "remark": row.remark,
            "impact": row.impact,
            "skipped": row.is_skipped,
            "verification": row.verification,
        },
    )
    db.commit()
    return build_rows(db, principal, rfp, [s])[0]


def verify_row(db: Session, principal: Principal, section_id: uuid.UUID, body: VerifyIn) -> ComplianceRowOut:
    s, rfp = _section(db, principal, section_id)
    access.require_not_archived(rfp)
    row = db.get(ComplianceRow, s.id)
    if row is None or not row.code:
        raise Conflict("Set a compliance code before verifying.", code="no_code")
    if row.set_by == principal.user_id:
        raise Forbidden("You set this compliance statement; another reviewer must verify it.", code="self_verification")
    caps = _caps(
        principal, rfp, _roles(db, [s.id], principal.user_id).get(s.id, set()), row, access.can_manage(principal, rfp)
    )
    if not caps.can_verify:
        raise Forbidden(
            "Only a reviewer with the verify permission can verify compliance statements.",
            code="permission_denied",
            extra={"missing": ["verify_compliance"]},
        )
    cur = current_responses(db, [s.id]).get(s.id)
    before = {"verification": row.verification, "code": row.code}
    row.verification = body.decision
    row.verified_by, row.verified_at = principal.user_id, utcnow()
    row.verified_response_id = cur.id if cur else None
    row.verification_comment = (body.comment or "").strip() or None
    _audit(
        db,
        principal,
        rfp,
        f"compliance.{body.decision}",
        s.id,
        before=before,
        after={
            "verification": row.verification,
            "code": row.code,
            "response_version": cur.version_no if cur else None,
            "comment": row.verification_comment,
        },
    )
    db.commit()
    return build_rows(db, principal, rfp, [s])[0]


# ---------------------------------------------------------------------------------------------- runs


def start_run(
    db: Session,
    principal: Principal,
    rfp_id: uuid.UUID,
    *,
    override_reason: str | None = None,
    section_id: uuid.UUID | None = None,
) -> ComplianceRun:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    access.require_not_archived(rfp)
    if not can_run(principal, rfp):
        raise Forbidden(
            "Only the RFP owner or a compliance lead can run the assessment.",
            code="permission_denied",
            extra={"missing": ["run_compliance"]},
        )
    running = db.execute(
        select(ComplianceRun.id).where(ComplianceRun.rfp_id == rfp.id, ComplianceRun.status == "running")
    ).first()
    if running:
        raise Conflict("An assessment is already running for this RFP.", code="compliance_running")
    rfp_vocabulary(db, rfp)
    sections = requirement_sections(db, rfp.id)
    rows = _rows(db, [s.id for s in sections])
    if section_id is not None:
        target = [s for s in sections if s.id == section_id]
        if not target:
            raise NotFound()
        scope = "section"
    else:
        target = [s for s in sections if not (rows.get(s.id) and rows[s.id].is_skipped)]
        if not target:
            raise Conflict("There are no requirements to assess.", code="nothing_to_assess")
        currents = current_responses(db, [s.id for s in target])
        unanswered = sum(1 for s in target if not (currents.get(s.id) and currents[s.id].body_text.strip()))
        scope = "all"
        if unanswered:
            if not override_reason or not override_reason.strip():
                raise Conflict(
                    f"{unanswered} requirement(s) have no answer yet. The full assessment is available once every "
                    "requirement has an answer.",
                    code="compliance_gated",
                    extra={"unanswered": unanswered},
                )
            if not principal.can("override_export_validation"):
                raise Forbidden(
                    "Only an administrator can run the assessment before every requirement is answered.",
                    code="permission_denied",
                    extra={"missing": ["override_export_validation"]},
                )
    run = ComplianceRun(
        rfp_id=rfp.id,
        scope=scope,
        section_ids=[str(s.id) for s in target],
        override_reason=(override_reason or "").strip() or None if scope == "all" else None,
        started_by=principal.user_id,
    )
    db.add(run)
    db.flush()
    _audit(
        db,
        principal,
        rfp,
        "compliance.assessment_started",
        run.id,
        entity_type="compliance_run",
        after={"scope": scope, "sections": len(target), "override_reason": run.override_reason},
    )
    db.commit()
    from yrfp.summary import processing

    processing.schedule_compliance(db, tenant_id=rfp.tenant_id, run_id=run.id, user_id=principal.user_id)
    db.expire_all()
    return db.get(ComplianceRun, run.id) or run


# ---------------------------------------------------------------------------------------------- evidence


def _evidence_out(db: Session, principal: Principal, items: list[SectionEvidence]) -> list[EvidenceOut]:
    lib_ids = [e.library_item_id for e in items if e.library_item_id]
    libs = (
        {i.id: i for i in db.execute(select(LibraryItem).where(LibraryItem.id.in_(lib_ids))).scalars()}
        if lib_ids
        else {}
    )
    users = _users(db, [e.added_by for e in items])
    out: list[EvidenceOut] = []
    for e in items:
        lib = libs.get(e.library_item_id) if e.library_item_id else None
        visible = lib is not None and (lib.is_shared or principal.has_domain(lib.business_domain_id))
        out.append(
            EvidenceOut(
                id=str(e.id),
                kind=e.kind,
                library_item_id=str(e.library_item_id) if e.library_item_id else None,
                name=(lib.name if lib and visible else "Library item (not available)")
                if e.kind == "library_item"
                else (e.filename or "file"),
                approval=lib.approval if lib and visible else None,
                unavailable=e.kind == "library_item" and (not visible or lib is None or lib.archived_at is not None),
                filename=e.filename,
                size_bytes=e.size_bytes,
                note=e.note,
                added_by=users.get(e.added_by),
                added_at=e.added_at,
            )
        )
    return out


def _active_evidence(db: Session, section_ids: list[uuid.UUID]) -> list[SectionEvidence]:
    if not section_ids:
        return []
    return list(
        db.execute(
            select(SectionEvidence)
            .where(SectionEvidence.section_id.in_(section_ids), SectionEvidence.removed_at.is_(None))
            .order_by(SectionEvidence.added_at)
        ).scalars()
    )


def _can_edit_evidence(db: Session, principal: Principal, rfp: Rfp, s: Section) -> bool:
    roles = _roles(db, [s.id], principal.user_id).get(s.id, set())
    return _caps(principal, rfp, roles, None, access.can_manage(principal, rfp)).can_edit


def section_evidence(db: Session, principal: Principal, section_id: uuid.UUID) -> SectionEvidenceOut:
    s, rfp = _section(db, principal, section_id)
    return SectionEvidenceOut(
        section_id=str(s.id),
        required=evidence_required(s),
        required_auto=s.evidence_required is None,
        can_edit=_can_edit_evidence(db, principal, rfp, s) and s.node_kind == "leaf",
        items=_evidence_out(db, principal, _active_evidence(db, [s.id])),
    )


def _require_evidence_editor(db: Session, principal: Principal, rfp: Rfp, s: Section) -> None:
    access.require_not_archived(rfp)
    if s.node_kind != "leaf":
        raise Conflict("Evidence is linked to requirements, not to headings.", code="not_a_requirement")
    if not _can_edit_evidence(db, principal, rfp, s):
        raise Forbidden("Only the section owner or a contributor can change evidence.", code="not_assigned")


def link_library_item(
    db: Session, principal: Principal, section_id: uuid.UUID, item_id: uuid.UUID, note: str | None
) -> SectionEvidenceOut:
    from yrfp.drafting.service import retrieval_scope

    s, rfp = _section(db, principal, section_id)
    _require_evidence_editor(db, principal, rfp, s)
    item = db.get(LibraryItem, item_id)
    domains, _types = retrieval_scope(db, principal.domain_ids, rfp)
    if (
        item is None
        or item.tenant_id != rfp.tenant_id
        or item.archived_at is not None
        or not (item.is_shared or item.business_domain_id in domains)
    ):
        # Same rule as drafting sources: the RFP's domains the user belongs to, plus SHARED content (D-053).
        raise NotFound("Library item not found in this RFP's business domains.")
    dup = db.execute(
        select(SectionEvidence.id).where(
            SectionEvidence.section_id == s.id,
            SectionEvidence.library_item_id == item.id,
            SectionEvidence.removed_at.is_(None),
        )
    ).first()
    if dup:
        raise Conflict("This library item is already linked.", code="duplicate_evidence")
    e = SectionEvidence(
        tenant_id=rfp.tenant_id,
        rfp_id=rfp.id,
        section_id=s.id,
        kind="library_item",
        library_item_id=item.id,
        note=(note or "").strip() or None,
        added_by=principal.user_id,
    )
    db.add(e)
    db.flush()
    _audit(db, principal, rfp, "evidence.linked", s.id, after={"library_item": item.name, "evidence": str(e.id)})
    db.commit()
    return section_evidence(db, principal, s.id)


def upload_evidence(
    db: Session,
    storage: Storage,
    settings: Settings,
    principal: Principal,
    section_id: uuid.UUID,
    filename: str,
    data: io.BytesIO,
    note: str | None,
) -> SectionEvidenceOut:
    s, rfp = _section(db, principal, section_id)
    _require_evidence_editor(db, principal, rfp, s)
    name = safe_filename(filename)
    size = _size(data)
    try:
        if size == 0:
            raise UploadRejected("The file is empty.")
        if size > settings.max_upload_bytes:
            raise UploadRejected(f"The file is larger than the {settings.max_upload_bytes // (1024 * 1024)} MB limit.")
        kind = detect_library(name, data)
        if kind.file_type not in LIBRARY_TYPES or kind.file_type in ("msg", "eml", "html"):
            raise UploadRejected(f"Files of type .{kind.file_type} cannot be attached as evidence.")
        status, detail = scanner.scan(data, settings)
        if status == "infected":
            raise UploadRejected(f"The file was rejected by the malware scanner ({detail}).")
    except UploadRejected as exc:
        raise AppError(str(exc), code="upload_rejected") from exc
    key = new_key("evidence")
    storage.put(key, data)
    e = SectionEvidence(
        tenant_id=rfp.tenant_id,
        rfp_id=rfp.id,
        section_id=s.id,
        kind="file",
        filename=name,
        file_type=kind.file_type,
        content_type=kind.content_type,
        size_bytes=size,
        sha256=_sha256(data),
        storage_key=key,
        scan_status=status,
        note=(note or "").strip() or None,
        added_by=principal.user_id,
    )
    db.add(e)
    db.flush()
    _audit(db, principal, rfp, "evidence.uploaded", s.id, after={"file": name, "evidence": str(e.id), "size": size})
    db.commit()
    return section_evidence(db, principal, s.id)


def remove_evidence(
    db: Session, principal: Principal, section_id: uuid.UUID, evidence_id: uuid.UUID
) -> SectionEvidenceOut:
    s, rfp = _section(db, principal, section_id)
    _require_evidence_editor(db, principal, rfp, s)
    e = db.get(SectionEvidence, evidence_id)
    if e is None or e.section_id != s.id or e.removed_at is not None:
        raise NotFound()
    e.removed_at, e.removed_by = utcnow(), principal.user_id
    _audit(db, principal, rfp, "evidence.removed", s.id, after={"evidence": str(e.id), "name": e.filename})
    db.commit()
    return section_evidence(db, principal, s.id)


def set_evidence_required(
    db: Session, principal: Principal, section_id: uuid.UUID, required: bool | None
) -> SectionEvidenceOut:
    s, rfp = _section(db, principal, section_id)
    _require_evidence_editor(db, principal, rfp, s)
    before = s.evidence_required
    s.evidence_required = required
    _audit(
        db, principal, rfp, "evidence.required_changed", s.id, before={"required": before}, after={"required": required}
    )
    db.commit()
    return section_evidence(db, principal, s.id)


def evidence_file(db: Session, principal: Principal, evidence_id: uuid.UUID) -> SectionEvidence:
    e = db.get(SectionEvidence, evidence_id)
    if e is None or e.removed_at is not None or e.kind != "file" or not e.storage_key:
        raise NotFound()
    _section(db, principal, e.section_id)  # 404 unless the RFP is visible
    if e.scan_status not in ("clean", "skipped"):
        raise NotFound()
    return e


def evidence_summary(db: Session, principal: Principal, rfp_id: uuid.UUID) -> EvidenceSummary:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    sections = requirement_sections(db, rfp.id)
    links = _active_evidence(db, [s.id for s in sections])
    outs = dict(zip([e.id for e in links], _evidence_out(db, principal, links), strict=True))
    by_section: dict[uuid.UUID, list[EvidenceOut]] = {}
    for e in links:
        by_section.setdefault(e.section_id, []).append(outs[e.id])
    rows = [
        EvidenceSummaryRow(
            section_id=str(s.id),
            path=s.path,
            name=s.name,
            required_level=s.required_level,
            required=evidence_required(s),
            count=len(by_section.get(s.id, [])),
            items=by_section.get(s.id, []),
        )
        for s in sections
        if evidence_required(s) or by_section.get(s.id)
    ]
    return EvidenceSummary(
        total_links=len(links),
        required=sum(1 for r in rows if r.required),
        missing=sum(1 for r in rows if r.required and r.count == 0),
        rows=rows,
    )


def has_support(
    db: Session, section_ids: list[uuid.UUID], currents: dict[uuid.UUID, SectionResponse]
) -> set[uuid.UUID]:
    """Sections whose answer is backed by something: cited library passages or linked evidence."""
    cites = citation_counts(db, [r.id for r in currents.values()])
    ev = evidence_counts(db, section_ids)
    return {sid for sid in section_ids if ev.get(sid) or (currents.get(sid) and cites.get(currents[sid].id))}


__all__ = ["Unprocessable", "compute_stats", "overview"]
