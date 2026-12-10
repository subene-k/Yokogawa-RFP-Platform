"""Proposal outline service (Phase 12): the RFP's proposal structure on the client's master proposal TOC.

The structure is recomputed on every read from the catalogue, the requirements' master codes and the decisions
stored on ``ProposalOutline``; nothing is cached that could drift from the requirements.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from yrfp.audit import service as audit
from yrfp.auth.principal import Principal
from yrfp.core.config import Settings
from yrfp.core.errors import AppError, Conflict, Forbidden, NotFound
from yrfp.files.storage import Storage, new_key
from yrfp.models import (
    ComplianceRow,
    ComplianceVocabulary,
    Export,
    LibraryAsset,
    LibraryItem,
    Rfp,
    RfpCompliance,
    RfpFile,
    Section,
    SectionAssignee,
    SectionResponse,
    User,
)
from yrfp.outline import assets, logic, tagging
from yrfp.outline import catalog as catalogs
from yrfp.outline.schemas import (
    ApplyOwnersOut,
    ArchitectureCandidate,
    ArchitectureChoiceIn,
    ArchitectureOut,
    CatalogOut,
    CatalogSectionOut,
    ClauseOut,
    CrossRefOut,
    MasterCodeOut,
    OutlineEntryOut,
    OutlineExportIn,
    OutlineOut,
    OutlinePatch,
    RuleHintOut,
    RulesOut,
    TaggingStats,
)
from yrfp.rfps import access

COMPLIANCE_CODES = ("E", "C", "CC", "V", "A", "N", "na")
DEVIATION_CODES = frozenset({"V", "A"})
_CANONICAL_TO_CODE = {
    "comply": "C",
    "comply_with_clarification": "CC",
    "enhancement": "E",
    "alternative": "A",
    "option": "A",
    "deviation": "V",
    "exception": "V",
    "not_applicable": "na",
}
# Internal notes that must never reach the buyer (lesson from the BAPCO table: 'YMA to confirm' in clarifications).
INTERNAL_MARKERS = re.compile(r"\b(to\s+confirm|tbc|tbd|to\s+be\s+confirmed|internal|YMA|YEA)\b|\?\?", re.IGNORECASE)


def _uuid(value: str | None, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise NotFound(f"Unknown {what}.") from exc


# ------------------------------------------------------------------------------------------------ catalogue


def catalog_out(catalog_id: str) -> CatalogOut:
    try:
        cat = catalogs.load(catalog_id)
    except KeyError as exc:
        raise NotFound("Unknown catalogue.") from exc
    return CatalogOut(
        id=cat.id,
        version=cat.version,
        name=cat.name,
        proposal_type=cat.proposal_type,
        groups=cat.groups,
        codes=[
            MasterCodeOut(code=c, subject=s, group=c[0], answered_in=cat.answering_section(c))
            for c, s in cat.codes.items()
        ],
        sections=[
            CatalogSectionOut(
                number=s.number,
                title=s.title,
                level=s.level,
                include=s.include,
                when=s.when,
                triggers=list(s.triggers),
                codes=list(s.codes),
                owners=list(s.owners),
                source=s.source,
                evidence=s.evidence,
            )
            for s in cat.sections
        ],
    )


# ------------------------------------------------------------------------------------------------ loading


def context(db: Session, principal: Principal, rfp_id: uuid.UUID) -> tuple[Rfp, catalogs.Catalog]:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    cat = catalogs.for_rfp(db, rfp)
    if cat is None:
        raise Conflict(
            "This RFP has no proposal type with a master proposal TOC. Select DES-TMS on the RFP to use it.",
            code="no_master_catalog",
        )
    return rfp, cat


def get_or_create(db: Session, rfp: Rfp, cat: catalogs.Catalog, user_id: uuid.UUID | None) -> Any:
    from yrfp.models import ProposalOutline

    row = db.execute(select(ProposalOutline).where(ProposalOutline.rfp_id == rfp.id)).scalar_one_or_none()
    if row is None:
        row = ProposalOutline(
            tenant_id=rfp.tenant_id,
            rfp_id=rfp.id,
            catalog_id=cat.id,
            catalog_version=cat.version,
            rules={},
            sections={},
            order=[],
            buyer_chapters=[],
            cross_refs={},
            role_owners={},
            architecture={},
            created_by=user_id,
        )
        db.add(row)
        db.flush()
    return row


def all_nodes(db: Session, rfp_id: uuid.UUID) -> list[Section]:
    """Every live node in document order (tree order by path segments)."""
    rows = list(db.execute(select(Section).where(Section.rfp_id == rfp_id, Section.deleted_at.is_(None))).scalars())

    def key(s: Section) -> tuple[Any, ...]:
        out: list[Any] = []
        for part in re.split(r"[.]", s.path or ""):
            out.append((0, int(part), "") if part.isdigit() else (1, 0, part))
        return tuple(out)

    return sorted(rows, key=key)


def tags_for(cat: catalogs.Catalog, nodes: list[Section]) -> list[logic.Tag]:
    out = []
    for i, s in enumerate(nodes):
        if s.node_kind != "leaf":
            continue
        out.append(
            logic.Tag(
                id=s.id,
                clause=s.number or s.path,
                name=s.name,
                text=s.requirement_text or "",
                code=cat.normalise(s.master_code) if s.master_code else catalogs.UNMAPPED,
                ordinal=i,
                file_id=s.source_file_id,
                node_role=s.node_role,
            )
        )
    return out


def compute(cat: catalogs.Catalog, row: Any, nodes: list[Section]) -> logic.Outline:
    overrides = dict(row.sections or {})
    return logic.build(
        cat,
        tags_for(cat, nodes),
        logic.Rules.from_json(row.rules),
        overrides=overrides,
        order=list(row.order or []),
        buyer_chapters=list(row.buyer_chapters or []),
    )


def _users(db: Session, ids: set[uuid.UUID]) -> dict[str, str]:
    if not ids:
        return {}
    return {str(u.id): u.display_name for u in db.execute(select(User).where(User.id.in_(ids))).scalars()}


def _owner_of(entry: logic.Entry, role_owners: dict[str, Any]) -> str | None:
    if entry.owner_user_id:
        return entry.owner_user_id
    for role in entry.owners:
        if role_owners.get(role):
            return str(role_owners[role])
    return None


def _clause(t: logic.Tag, reason: str | None = None) -> ClauseOut:
    return ClauseOut(id=str(t.id), clause=t.clause, name=t.name, code=t.code, reason=reason)


def _can_edit(principal: Principal, rfp: Rfp) -> bool:
    return access.can_manage(principal, rfp) and rfp.archived_at is None


def overview(db: Session, principal: Principal, rfp_id: uuid.UUID) -> OutlineOut:
    rfp, cat = context(db, principal, rfp_id)
    row = get_or_create(db, rfp, cat, principal.user_id)
    db.commit()
    nodes = all_nodes(db, rfp.id)
    out = compute(cat, row, nodes)
    leaves = [s for s in nodes if s.node_kind == "leaf"]
    hints = tagging.detect_rules(leaves)
    rules = row.rules or {}
    owner_ids = {uuid.UUID(v) for v in (row.role_owners or {}).values() if v}
    owner_ids |= {uuid.UUID(e.owner_user_id) for e in out.entries if e.owner_user_id}
    arch = dict(row.architecture or {})
    if arch.get("reviewedBy"):
        owner_ids.add(uuid.UUID(arch["reviewedBy"]))
    names = _users(db, owner_ids)
    by_key = {e.key: e for e in out.entries}
    cross = []
    for t in tags_for(cat, nodes):
        if t.code == "A1.1" and t.node_role != "informational":
            key = (row.cross_refs or {}).get(str(t.id)) or _suggest_section(out, t)
            cross.append(
                CrossRefOut(
                    section_id=str(t.id),
                    clause=t.clause,
                    name=t.name,
                    outline_key=key,
                    outline_number=out.number_of(key),
                )
            )
    checklist = [
        _clause(t)
        for t in tags_for(cat, nodes)
        if t.node_role != "informational" and any(cat.code_matches(t.code, c) for c in ("C1", "C2", "C9"))
    ]
    return OutlineOut(
        rfp_id=str(rfp.id),
        catalog_id=cat.id,
        catalog_version=cat.version,
        catalog_name=cat.name,
        rules=RulesOut(
            deviations_allowed=rules.get("deviationsAllowed"),
            assumptions_allowed=rules.get("assumptionsAllowed"),
            separate_commercial=bool(rules.get("separateCommercial")),
            buyer_structure=bool(rules.get("buyerStructure")),
            confirmed=bool(rules.get("confirmed")),
            hints=[
                RuleHintOut(rule=h.rule, value=h.value, clause=h.clause, section_id=str(h.section_id), quote=h.quote)
                for h in hints[:20]
            ],
        ),
        entries=[
            OutlineEntryOut(
                key=e.key,
                number=e.number,
                title=e.title,
                level=e.level,
                kind=e.kind,
                included=e.included,
                reason=e.reason,
                auto_included=e.auto_included,
                overridden=e.overridden,
                owner_roles=e.owners,
                owner_user_id=_owner_of(e, row.role_owners or {}),
                owner_name=names.get(_owner_of(e, row.role_owners or {}) or ""),
                codes=e.codes,
                requirement_count=len(e.requirement_ids),
                trigger_clauses=e.trigger_clauses,
                volume=e.volume,
                variant=e.variant,
            )
            for e in out.entries
        ],
        unmapped=[_clause(t) for t in out.unmapped],
        out_of_scope=[_clause(t) for t in out.out_of_scope],
        unplaced=[
            _clause(t, f"Answered in {sec}, which is excluded ({by_key[sec].reason if sec in by_key else ''})")
            for t, sec in out.unplaced
        ],
        compliance_only=len(out.compliance_only),
        tagging=TaggingStats(
            leaves=len(leaves),
            tagged=sum(1 for s in leaves if s.master_code and s.master_code not in catalogs.REVIEW_CODES),
            untagged=sum(1 for s in leaves if not s.master_code),
            unmapped=sum(1 for s in leaves if s.master_code in catalogs.REVIEW_CODES),
            reviewed=sum(1 for s in leaves if s.master_code_reviewed),
        ),
        cross_refs=cross,
        role_owners={k: str(v) for k, v in (row.role_owners or {}).items() if v},
        architecture=ArchitectureOut(
            asset_id=arch.get("assetId"),
            source_item_id=arch.get("itemId"),
            source_name=arch.get("itemName"),
            caption=arch.get("caption"),
            replaced=bool(arch.get("replacementKey")),
            reviewed=bool(arch.get("reviewed")),
            reviewed_by=names.get(arch.get("reviewedBy") or ""),
            flagged_names=list(arch.get("flaggedNames") or []),
            checklist=checklist,
        ),
        can_edit=_can_edit(principal, rfp),
        version=row.version,
    )


_WORD = re.compile(r"[a-z]{4,}")


def _suggest_section(out: logic.Outline, t: logic.Tag) -> str | None:
    """Best-effort default for the buyer cross-reference: the included section sharing most title words."""
    words = set(_WORD.findall(f"{t.name} {t.text[:300]}".lower()))
    best, score = None, 0
    for e in out.included:
        common = len(words & set(_WORD.findall(e.title.lower())))
        if common > score:
            best, score = e.key, common
    return best


# ------------------------------------------------------------------------------------------------ changes


def _audit(db: Session, principal: Principal, rfp: Rfp, action: str, after: dict[str, Any]) -> None:
    audit.record(
        db,
        tenant_id=rfp.tenant_id,
        actor=principal,
        action=action,
        entity_type="rfp",
        entity_id=rfp.id,
        business_domain_id=rfp.business_domain_id,
        after=after,
        request_id=principal.request_id,
        ip_hash=principal.ip_hash,
    )


def _check_user(db: Session, rfp: Rfp, raw: str | None) -> str | None:
    if not raw:
        return None
    uid = _uuid(raw, "user")
    u = db.get(User, uid)
    if u is None or u.tenant_id != rfp.tenant_id or not u.is_active:
        raise AppError("The selected user cannot own sections of this RFP.", code="invalid_owner")
    return str(uid)


def update(db: Session, principal: Principal, rfp_id: uuid.UUID, body: OutlinePatch) -> OutlineOut:
    rfp, cat = context(db, principal, rfp_id)
    if not access.can_manage(principal, rfp):
        raise Forbidden("Only the RFP owner or a user who manages RFPs can change the proposal outline.")
    access.require_not_archived(rfp)
    row = get_or_create(db, rfp, cat, principal.user_id)
    if body.version != row.version:
        raise Conflict("The outline was changed by someone else. Reload and try again.", code="version_conflict")
    changes: dict[str, Any] = {}
    if body.rules is not None:
        row.rules = {
            "deviationsAllowed": body.rules.deviations_allowed,
            "assumptionsAllowed": body.rules.assumptions_allowed,
            "separateCommercial": body.rules.separate_commercial,
            "buyerStructure": body.rules.buyer_structure,
            "confirmed": body.rules.confirmed,
            "confirmedBy": str(principal.user_id),
        }
        changes["rules"] = row.rules
    if body.sections is not None:
        known = {s.number for s in cat.sections} | {f"buyer:{c.get('id')}" for c in row.buyer_chapters or []}
        current = dict(row.sections or {})
        for ov in body.sections:
            if ov.key not in known:
                raise AppError(f"Unknown outline section {ov.key}.", code="unknown_section")
            item = dict(current.get(ov.key) or {})
            if ov.include is not None and not (ov.reason or "").strip():
                raise AppError("Give a reason when you include or exclude a section by hand.", code="reason_required")
            item.update(
                {
                    "include": ov.include,
                    "reason": (ov.reason or "").strip() or None,
                    "by": principal.display_name,
                    "title": (ov.title or "").strip() or None,
                    "ownerId": _check_user(db, rfp, ov.owner_id),
                }
            )
            current[ov.key] = item
        row.sections = current
        changes["sections"] = [o.model_dump(by_alias=True) for o in body.sections]
    if body.order is not None:
        row.order = list(dict.fromkeys(body.order))
        changes["order"] = row.order
    if body.buyer_chapters is not None:
        row.buyer_chapters = [
            {"id": c.id, "title": c.title, "after": c.after, "ownerId": _check_user(db, rfp, c.owner_id)}
            for c in body.buyer_chapters
        ]
        changes["buyerChapters"] = row.buyer_chapters
    if body.cross_refs is not None:
        refs = dict(row.cross_refs or {})
        refs.update({k: v for k, v in body.cross_refs.items()})
        row.cross_refs = {k: v for k, v in refs.items() if v}
        changes["crossRefs"] = len(row.cross_refs)
    if body.role_owners is not None:
        owners = dict(row.role_owners or {})
        for role, uid in body.role_owners.items():
            if role not in catalogs.ROLE_LABELS:
                raise AppError(f"Unknown role {role}.", code="unknown_role")
            owners[role] = _check_user(db, rfp, uid)
        row.role_owners = {k: v for k, v in owners.items() if v}
        changes["roleOwners"] = row.role_owners
    row.version += 1
    row.updated_by = principal.user_id
    _audit(db, principal, rfp, "outline.update", changes)
    db.commit()
    return overview(db, principal, rfp_id)


def set_master_code(db: Session, principal: Principal, section_id: uuid.UUID, code: str) -> ClauseOut:
    s = db.get(Section, section_id)
    if s is None or s.deleted_at is not None:
        raise NotFound()
    rfp, cat = context(db, principal, s.rfp_id)
    if not (principal.can("edit_sections") or access.can_manage(principal, rfp)):
        raise Forbidden("You cannot change master codes on this RFP.")
    access.require_not_archived(rfp)
    norm = code.strip().upper()
    if norm not in cat.codes or norm.startswith("R"):
        raise AppError(f"{code} is not a master code of {cat.name}.", code="unknown_master_code")
    before = s.master_code
    s.master_code, s.master_code_source, s.master_code_reviewed = norm, "human", True
    _audit(
        db,
        principal,
        rfp,
        "requirement.master_code",
        {"sectionId": str(s.id), "clause": s.number or s.path, "from": before, "to": norm},
    )
    db.commit()
    return ClauseOut(id=str(s.id), clause=s.number or s.path, name=s.name, code=norm)


def start_tagging(
    db: Session, principal: Principal, settings: Settings, rfp_id: uuid.UUID, only_untagged: bool
) -> tuple[str, str]:
    rfp, _cat = context(db, principal, rfp_id)
    if not access.can_manage(principal, rfp):
        raise Forbidden("Only the RFP owner or a user who manages RFPs can re-tag requirements.")
    access.require_not_archived(rfp)
    if not settings.ai_enabled:
        raise AppError("AI features are switched off for this deployment.", code="ai_disabled")
    from yrfp.summary.processing import schedule_tagging

    job = schedule_tagging(
        db, tenant_id=rfp.tenant_id, rfp_id=rfp.id, user_id=principal.user_id, only_untagged=only_untagged
    )
    _audit(db, principal, rfp, "outline.tagging_started", {"onlyUntagged": only_untagged})
    db.commit()
    return str(job.id), job.status


def apply_owners(db: Session, principal: Principal, rfp_id: uuid.UUID) -> ApplyOwnersOut:
    """Give every requirement of an outline section the section's owner, where the requirement has none yet."""
    from yrfp.requirements import service as req_service

    rfp, cat = context(db, principal, rfp_id)
    if not req_service.can_assign(principal, rfp):
        raise Forbidden("You cannot assign sections on this RFP.", code="cannot_assign")
    access.require_not_archived(rfp)
    row = get_or_create(db, rfp, cat, principal.user_id)
    out = compute(cat, row, all_nodes(db, rfp.id))
    owned = set(
        db.execute(
            select(SectionAssignee.section_id)
            .join(Section, Section.id == SectionAssignee.section_id)
            .where(Section.rfp_id == rfp.id, SectionAssignee.role == "owner")
        ).scalars()
    )
    assigned = skipped = 0
    for e in out.included:
        uid = _owner_of(e, row.role_owners or {})
        if not uid:
            skipped += len(e.requirement_ids)
            continue
        user = req_service._assignable(db, rfp, uuid.UUID(uid))
        for sid in e.requirement_ids:
            if sid in owned:
                skipped += 1
                continue
            s = db.get(Section, sid)
            if s is None:
                continue
            req_service._assign(db, principal, rfp, s, user, "owner")
            owned.add(sid)
            assigned += 1
    _audit(db, principal, rfp, "outline.owners_applied", {"assigned": assigned, "skipped": skipped})
    db.commit()
    return ApplyOwnersOut(assigned=assigned, skipped=skipped)


# ------------------------------------------------------------------------------------------------ export


def compliance_code(row: ComplianceRow | None, canonical: dict[str, str]) -> str | None:
    if row is None or row.is_skipped or not row.code:
        return None
    if row.code in COMPLIANCE_CODES:
        return row.code
    if row.code.upper() in ("C", "CC", "V", "A", "N", "E"):
        return row.code.upper()
    if row.code.lower() == "na":
        return "na"
    return _CANONICAL_TO_CODE.get(canonical.get(row.code, ""))


def _canonical_map(db: Session, rfp: Rfp) -> dict[str, str]:
    link = db.get(RfpCompliance, rfp.id)
    vocab = db.get(ComplianceVocabulary, link.vocabulary_id) if link and link.vocabulary_id else None
    return {c["code"]: c.get("canonical", "") for c in (vocab.codes if vocab else [])}


def bundle(db: Session, rfp: Rfp, cat: catalogs.Catalog, row: Any) -> dict[str, Any]:
    """Everything the renderers need, frozen into the export snapshot."""
    nodes = all_nodes(db, rfp.id)
    out = compute(cat, row, nodes)
    ids = [s.id for s in nodes]
    responses = {
        r.section_id: r
        for r in db.execute(
            select(SectionResponse).where(SectionResponse.section_id.in_(ids), SectionResponse.is_current.is_(True))
        ).scalars()
    }
    crow = {r.section_id: r for r in db.execute(select(ComplianceRow).where(ComplianceRow.rfp_id == rfp.id)).scalars()}
    canonical = _canonical_map(db, rfp)
    owners_by_section = {
        sid: uid
        for sid, uid in db.execute(
            select(SectionAssignee.section_id, SectionAssignee.user_id).where(
                SectionAssignee.section_id.in_(ids), SectionAssignee.role == "owner"
            )
        ).all()
    }
    names = _users(db, set(owners_by_section.values()) | {uuid.UUID(v) for v in (row.role_owners or {}).values()})
    answer_in: dict[uuid.UUID, str] = {}
    for e in out.included:
        for sid in e.requirement_ids + e.context_ids:
            answer_in[sid] = e.number
    done = ("approved", "acknowledged", "confirmed")
    reqs = []
    for i, s in enumerate(nodes):
        r = responses.get(s.id)
        c = crow.get(s.id)
        reqs.append(
            {
                "id": str(s.id),
                "clause": s.number or "",
                "path": s.path,
                "name": s.name,
                "text": s.requirement_text or "",
                "group": s.node_kind == "group",
                "role": s.node_role,
                "depth": s.depth,
                "ordinal": i,
                "code": cat.normalise(s.master_code) if s.master_code else None,
                "response": r.body_text if r else None,
                "approved": (s.status or "") in done and not s.needs_reapproval,
                "compliance": compliance_code(c, canonical),
                "remark": (c.remark if c else None) or None,
                "impact": (c.impact if c else None) or None,
                "fileId": str(s.source_file_id) if s.source_file_id else None,
                "answeredIn": answer_in.get(s.id),
                "owner": names.get(str(owners_by_section.get(s.id) or "")),
            }
        )
    files = {
        str(f.id): {"filename": f.filename, "title": f.filename.rsplit(".", 1)[0]}
        for f in db.execute(select(RfpFile).where(RfpFile.rfp_id == rfp.id)).scalars()
    }
    role_owners = row.role_owners or {}
    return {
        "catalog": {"id": cat.id, "version": cat.version},
        "rfp": {
            "title": rfp.title,
            "customer": rfp.customer,
            "reference": rfp.reference_number,
        },
        "rules": logic.Rules.from_json(row.rules).__dict__ | {"confirmed": bool((row.rules or {}).get("confirmed"))},
        "entries": [
            {
                "key": e.key,
                "number": e.number,
                "title": e.title,
                "level": e.level,
                "kind": e.kind,
                "included": e.included,
                "reason": e.reason,
                "owners": [catalogs.ROLE_LABELS.get(o, o) for o in e.owners],
                "ownerName": names.get(_owner_of(e, role_owners) or ""),
                "codes": e.codes,
                "variant": e.variant,
                "volume": e.volume,
                "requirementIds": [str(i) for i in e.requirement_ids],
                "contextIds": [str(i) for i in e.context_ids],
                "triggerClauses": e.trigger_clauses,
            }
            for e in out.entries
        ],
        "requirements": reqs,
        "files": files,
        "unmapped": [_clause(t).model_dump(by_alias=True) for t in out.unmapped],
        "outOfScope": [_clause(t).model_dump(by_alias=True) for t in out.out_of_scope],
        "unplaced": [_clause(t, sec).model_dump(by_alias=True) for t, sec in out.unplaced],
        "crossRefs": [
            {
                "clause": t.clause,
                "name": t.name,
                "number": out.number_of((row.cross_refs or {}).get(str(t.id)) or _suggest_section(out, t)),
            }
            for t in tags_for(cat, nodes)
            if t.code == "A1.1" and t.node_role != "informational"
        ],
        "architecture": dict(row.architecture or {}),
        "drafts": {
            k: v.get("draft") for k, v in (row.sections or {}).items() if isinstance(v, dict) and v.get("draft")
        },
    }


def checks(b: dict[str, Any], variant: str) -> list[dict[str, Any]]:
    """Readiness checks; blocking only for the customer export (the internal draft shows them as warnings)."""
    leaves = [r for r in b["requirements"] if not r["group"]]
    rules = b["rules"]
    uncoded = sum(1 for r in leaves if not r["compliance"])
    devs = sum(1 for r in leaves if r["compliance"] in DEVIATION_CODES)
    internal = sum(1 for r in leaves if r["remark"] and INTERNAL_MARKERS.search(r["remark"]))
    arch = b["architecture"]
    by_id = {r["id"]: r for r in leaves}
    unanswered = sum(
        1
        for e in b["entries"]
        if e["included"]
        for rid in e["requirementIds"]
        if rid in by_id and not by_id[rid]["response"]
    )
    customer = variant == "customer"
    items = [
        ("tender_rules", "Tender rules not confirmed", 0 if rules.get("confirmed") else 1, True),
        ("unmapped", "Requirements held as unmapped (U1/U2)", len(b["unmapped"]), True),
        ("unplaced", "Requirements whose section is excluded", len(b["unplaced"]), True),
        ("uncoded", "Clauses without a compliance code", uncoded, True),
        (
            "deviations_forbidden",
            "V / A codes although the tender forbids deviations",
            devs if rules.get("deviations_allowed") is False else 0,
            True,
        ),
        ("internal_notes", "Internal notes in buyer-facing clarifications", internal, True),
        ("architecture", "Architecture drawing not reviewed by engineering", 0 if arch.get("reviewed") else 1, True),
        ("unanswered", "Mapped requirements without an answer", unanswered, False),
    ]
    return [
        {"key": k, "label": label, "count": n, "blocking": bool(customer and block and n)}
        for k, label, n, block in items
        if n
    ]


def create_export(
    db: Session, principal: Principal, settings: Settings, rfp_id: uuid.UUID, body: OutlineExportIn
) -> Export:
    rfp, cat = context(db, principal, rfp_id)
    if not principal.can("export_rfp"):
        raise Forbidden("You do not have permission to export RFPs.", code="permission_denied")
    access.require_not_archived(rfp)
    row = get_or_create(db, rfp, cat, principal.user_id)
    b = bundle(db, rfp, cat, row)
    found = checks(b, body.variant)
    blocking = [c for c in found if c["blocking"]]
    override = (body.override_reason or "").strip()
    if blocking and not override:
        raise Conflict(
            "The customer export is blocked: " + "; ".join(f"{c['label']} ({c['count']})" for c in blocking) + ".",
            code="export_blocked",
            extra={"checks": [c["key"] for c in blocking]},
        )
    if blocking and not principal.can("override_export_validation"):
        raise Forbidden(
            "Only users allowed to override export validation can export with open issues.",
            code="override_not_permitted",
        )
    next_version = (
        db.execute(select(func.coalesce(func.max(Export.version_no), 0)).where(Export.rfp_id == rfp.id)).scalar_one()
        + 1
    )
    label = "internal draft" if body.variant == "internal" else "customer export"
    exp = Export(
        tenant_id=rfp.tenant_id,
        rfp_id=rfp.id,
        kind="proposal",
        version_no=next_version,
        template_name=f"{cat.name} v{cat.version} ({label})",
        template_version_no=cat.version,
        status="queued",
        pdf_status="pending" if body.include_pdf else "none",
        options={
            "mode": "master_toc",
            "variant": body.variant,
            "includePdf": body.include_pdf,
            "generate": body.generate,
            "includeCompliance": True,
        },
        values={},
        validation={"checks": found, "warnings": [], "ready": not blocking},
        override_reason=override if blocking else None,
        override_by=principal.user_id if blocking else None,
        snapshot=b,
        created_by=principal.user_id,
    )
    db.add(exp)
    db.flush()
    audit.record(
        db,
        tenant_id=rfp.tenant_id,
        actor=principal,
        action="export.create",
        entity_type="export",
        entity_id=exp.id,
        business_domain_id=rfp.business_domain_id,
        after={"version": exp.version_no, "mode": "master_toc", "variant": body.variant, "catalog": cat.id},
        request_id=principal.request_id,
        ip_hash=principal.ip_hash,
    )
    if blocking:
        audit.record(
            db,
            tenant_id=rfp.tenant_id,
            actor=principal,
            action="export.override",
            entity_type="export",
            entity_id=exp.id,
            business_domain_id=rfp.business_domain_id,
            after={"reason": override, "bypassed": {c["key"]: c["count"] for c in blocking}},
            request_id=principal.request_id,
            ip_hash=principal.ip_hash,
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


# ------------------------------------------------------------------------------------------------ architecture (rule 5)

IMAGE_MAGIC = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}
MAX_IMAGE = 10 * 1024 * 1024


def _known_customers(db: Session, rfp: Rfp) -> list[str]:
    rows = db.execute(
        select(Rfp.customer).where(Rfp.tenant_id == rfp.tenant_id, Rfp.id != rfp.id, Rfp.customer.is_not(None))
    ).scalars()
    return sorted({c.strip() for c in rows if c and c.strip()})


def architecture_candidates(
    db: Session, principal: Principal, settings: Settings, storage: Storage, rfp_id: uuid.UUID
) -> list[ArchitectureCandidate]:
    rfp, _cat = context(db, principal, rfp_id)
    from yrfp.library.service import visible_filter
    from yrfp.rfps import proposal_types as ptypes

    type_ids = [pt.id for pt, _ in ptypes.types_for_rfps(db, [rfp.id])[rfp.id]]
    found = assets.candidates(db, storage, settings, rfp, visible_filter(principal), type_ids)
    known = _known_customers(db, rfp)
    return [
        ArchitectureCandidate(
            asset_id=str(a.id),
            item_id=str(it.id),
            item_name=it.name,
            caption=a.caption,
            heading=a.heading,
            score=score,
            flagged_names=assets.flag_names(a.ocr_text, current_customer=rfp.customer, known_customers=known),
        )
        for a, it, score in found
    ]


def _arch_row(db: Session, principal: Principal, rfp_id: uuid.UUID) -> tuple[Rfp, Any]:
    rfp, cat = context(db, principal, rfp_id)
    access.require_not_archived(rfp)
    if not (access.can_manage(principal, rfp) or principal.can("edit_sections")):
        raise Forbidden("Only the RFP owner, a manager or a solution engineer can change the architecture.")
    row = get_or_create(db, rfp, cat, principal.user_id)
    return rfp, row


def choose_architecture(db: Session, principal: Principal, rfp_id: uuid.UUID, body: ArchitectureChoiceIn) -> OutlineOut:
    rfp, row = _arch_row(db, principal, rfp_id)
    arch = dict(row.architecture or {})
    if body.asset_id is not None:
        from yrfp.library.service import visible_filter

        aid = _uuid(body.asset_id, "asset")
        found = db.execute(
            select(LibraryAsset, LibraryItem)
            .join(LibraryItem, LibraryItem.id == LibraryAsset.library_item_id)
            .where(LibraryAsset.id == aid, visible_filter(principal))
        ).first()
        if found is None:
            raise NotFound("Drawing not found.")
        a, it = found
        arch = {
            "assetId": str(a.id),
            "itemId": str(it.id),
            "itemName": it.name,
            "caption": a.caption,
            "flaggedNames": assets.flag_names(
                a.ocr_text, current_customer=rfp.customer, known_customers=_known_customers(db, rfp)
            ),
            "reviewed": False,
        }
    if body.reviewed is not None:
        if not (arch.get("assetId") or arch.get("replacementKey")):
            raise AppError("Choose or upload a drawing before marking it reviewed.", code="no_architecture")
        arch["reviewed"] = body.reviewed
        arch["reviewedBy"] = str(principal.user_id) if body.reviewed else None
    row.architecture = arch
    row.version += 1
    row.updated_by = principal.user_id
    _audit(db, principal, rfp, "outline.architecture", {k: v for k, v in arch.items() if k != "flaggedNames"})
    db.commit()
    return overview(db, principal, rfp_id)


def upload_architecture(
    db: Session,
    principal: Principal,
    settings: Settings,
    storage: Storage,
    rfp_id: uuid.UUID,
    filename: str,
    data: bytes,
) -> OutlineOut:
    """Engineering's own drawing replaces the reused one (PNG / JPEG, scanned like every upload)."""
    rfp, row = _arch_row(db, principal, rfp_id)
    if not data or len(data) > MAX_IMAGE:
        raise AppError("The drawing must be a PNG or JPEG image of at most 10 MB.", code="invalid_image")
    ctype = next((t for magic, t in IMAGE_MAGIC.items() if data.startswith(magic)), None)
    if ctype is None:
        raise AppError("The drawing must be a PNG or JPEG image of at most 10 MB.", code="invalid_image")
    import io as _io

    from yrfp.files import scanner

    status, detail = scanner.scan(_io.BytesIO(data), settings)
    if status == "infected":
        raise AppError("The file was rejected by the virus scanner.", code="infected")
    if status == "failed":
        raise AppError("The virus scanner is not available; try again later.", code="scan_failed")
    key = new_key(f"outline/{rfp.id}")
    storage.put(key, _io.BytesIO(data))
    arch = dict(row.architecture or {})
    arch.update(
        {
            "replacementKey": key,
            "replacementName": filename[:200],
            "replacementType": ctype,
            "flaggedNames": [],
            "reviewed": True,
            "reviewedBy": str(principal.user_id),
        }
    )
    row.architecture = arch
    row.version += 1
    row.updated_by = principal.user_id
    _audit(db, principal, rfp, "outline.architecture", {"replaced": filename[:200], "scan": status, "detail": detail})
    db.commit()
    return overview(db, principal, rfp_id)


def architecture_image(
    db: Session, principal: Principal, storage: Storage, rfp_id: uuid.UUID, asset_id: str | None
) -> tuple[bytes, str]:
    """Preview of a candidate drawing or of the chosen / replaced one."""
    rfp, cat = context(db, principal, rfp_id)
    from yrfp.library.service import visible_filter

    if asset_id:
        found = db.execute(
            select(LibraryAsset)
            .join(LibraryItem, LibraryItem.id == LibraryAsset.library_item_id)
            .where(LibraryAsset.id == _uuid(asset_id, "asset"), visible_filter(principal))
        ).scalar_one_or_none()
        if found is None:
            raise NotFound("Drawing not found.")
        key: str | None = found.storage_key
        ctype: str = found.content_type
    else:
        row = get_or_create(db, rfp, cat, principal.user_id)
        arch = row.architecture or {}
        key, ctype = arch.get("replacementKey"), arch.get("replacementType") or "image/png"
        if not key and arch.get("assetId"):
            a = db.get(LibraryAsset, uuid.UUID(arch["assetId"]))
            if a is not None:
                key, ctype = a.storage_key, a.content_type
    if not key:
        raise NotFound("No drawing selected.")
    with storage.open(key) as fh:
        return fh.read(), ctype
