"""RFP management business rules."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any, Literal

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, aliased

from yrfp.audit import service as audit
from yrfp.auth.principal import Principal
from yrfp.core.config import Settings
from yrfp.core.db import utcnow
from yrfp.core.errors import AppError, Conflict, NotFound, PreconditionFailed
from yrfp.files.storage import Storage
from yrfp.models import BusinessDomain, DomainMembership, Rfp, RfpFile, RfpMember, User
from yrfp.rfps import access
from yrfp.rfps.files import IncomingFile, Rejection, is_downloadable, store_many
from yrfp.rfps.schemas import (
    AssignableUser,
    DomainBrief,
    FileRejection,
    MemberOut,
    RfpCapabilities,
    RfpCreate,
    RfpDetail,
    RfpFileOut,
    RfpListItem,
    RfpUpdate,
    UserBrief,
)
from yrfp.rfps.status import USER_TRANSITIONS, ensure_transition

SortKey = Literal["created_at", "-created_at", "updated_at", "-updated_at", "due_at", "-due_at", "title", "-title"]
_SORTS = {
    "created_at": Rfp.created_at,
    "updated_at": Rfp.updated_at,
    "due_at": Rfp.due_at,
    "title": func.lower(Rfp.title),
}


# ------------------------------------------------------------------ helpers


def _parse_uuid(value: str | None, what: str) -> uuid.UUID | None:
    if value is None:
        return None
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise AppError(f"Invalid {what}.", code="invalid_id") from exc


def _domain_for_code(db: Session, principal: Principal, code: str) -> BusinessDomain:
    d = db.execute(
        select(BusinessDomain).where(
            BusinessDomain.tenant_id == principal.tenant_id,
            BusinessDomain.code == code.strip().upper(),
            BusinessDomain.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if d is None or not principal.has_domain(d.id):
        # Unknown and not-permitted domains are indistinguishable to the caller.
        raise AppError("You do not have access to this business domain.", code="domain_not_permitted")
    return d


def _user_in_domain(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, domain_id: uuid.UUID) -> User:
    user = db.execute(
        select(User)
        .join(DomainMembership, DomainMembership.user_id == User.id)
        .where(
            User.id == user_id,
            User.tenant_id == tenant_id,
            User.is_active.is_(True),
            DomainMembership.business_domain_id == domain_id,
        )
    ).scalar_one_or_none()
    if user is None:
        raise AppError("The selected user is not an active member of this business domain.", code="user_not_in_domain")
    return user


def _brief(u: User) -> UserBrief:
    return UserBrief(id=str(u.id), display_name=u.display_name, email=u.email)


def _snapshot(rfp: Rfp) -> dict[str, Any]:
    return {
        "title": rfp.title,
        "customer": rfp.customer,
        "vertical": rfp.vertical,
        "reference_number": rfp.reference_number,
        "tender_type": rfp.tender_type,
        "brief": rfp.brief,
        "due_at": rfp.due_at.isoformat() if rfp.due_at else None,
        "owner_user_id": str(rfp.owner_user_id),
        "status": rfp.status,
    }


def capabilities(principal: Principal, rfp: Rfp) -> RfpCapabilities:
    manage = access.can_manage(principal, rfp)
    active = rfp.archived_at is None
    return RfpCapabilities(
        can_edit=manage and active,
        can_manage_files=manage and active,
        can_manage_team=manage and active,
        can_archive=manage,
        can_transition=sorted(t for (f, t) in USER_TRANSITIONS if f == rfp.status) if manage and active else [],
        can_record_outcome=manage and active and rfp.status == "submitted",
    )


# ------------------------------------------------------------------ queries


def _list_query(principal: Principal) -> Select[Any]:
    owner = aliased(User)
    creator = aliased(User)
    file_count = (
        select(func.count(RfpFile.id))
        .where(RfpFile.rfp_id == Rfp.id, RfpFile.removed_at.is_(None))
        .correlate(Rfp)
        .scalar_subquery()
    )
    return (
        select(Rfp, BusinessDomain, owner, creator.display_name, file_count)
        .join(BusinessDomain, BusinessDomain.id == Rfp.business_domain_id)
        .join(owner, owner.id == Rfp.owner_user_id)
        .outerjoin(creator, creator.id == Rfp.created_by)
        .where(access.visibility_filter(principal))
    )


def _to_item(row: Any) -> RfpListItem:
    rfp, domain, owner, creator_name, file_count = row
    return RfpListItem(
        id=str(rfp.id),
        title=rfp.title,
        customer=rfp.customer,
        reference_number=rfp.reference_number,
        status=rfp.status,
        outcome=rfp.outcome,
        due_at=rfp.due_at,
        domain=DomainBrief(id=str(domain.id), code=domain.code, name=domain.name),
        owner=_brief(owner),
        created_by_name=creator_name,
        created_at=rfp.created_at,
        updated_at=rfp.updated_at,
        archived_at=rfp.archived_at,
        file_count=file_count,
    )


def list_rfps(
    db: Session,
    principal: Principal,
    *,
    q: str | None,
    statuses: Sequence[str],
    domain: str | None,
    mine: bool,
    archived: bool,
    sort: str,
    page: int,
    page_size: int,
) -> tuple[list[RfpListItem], int]:
    stmt = _list_query(principal)
    stmt = stmt.where(Rfp.archived_at.is_not(None) if archived else Rfp.archived_at.is_(None))
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Rfp.title).like(like),
                func.lower(func.coalesce(Rfp.customer, "")).like(like),
                func.lower(func.coalesce(Rfp.reference_number, "")).like(like),
            )
        )
    if statuses:
        stmt = stmt.where(Rfp.status.in_(list(statuses)))
    if domain:
        stmt = stmt.where(BusinessDomain.code == domain.strip().upper())
    if mine:
        is_member = select(RfpMember.rfp_id).where(RfpMember.user_id == principal.user_id)
        stmt = stmt.where(or_(Rfp.owner_user_id == principal.user_id, Rfp.id.in_(is_member)))

    total = db.execute(select(func.count()).select_from(stmt.order_by(None).subquery())).scalar_one()
    key = sort.lstrip("-")
    col = _SORTS.get(key)
    if col is None:
        raise AppError("Unsupported sort.", code="invalid_sort")
    order = col.desc().nulls_last() if sort.startswith("-") else col.asc().nulls_last()
    rows = db.execute(stmt.order_by(order, Rfp.id).offset((page - 1) * page_size).limit(page_size)).all()
    return [_to_item(r) for r in rows], total


def detail(db: Session, principal: Principal, rfp_id: uuid.UUID) -> RfpDetail:
    row = db.execute(_list_query(principal).where(Rfp.id == rfp_id)).first()
    if row is None:
        raise NotFound()
    item = _to_item(row)
    rfp: Rfp = row[0]

    members = db.execute(
        select(RfpMember, User)
        .join(User, User.id == RfpMember.user_id)
        .where(RfpMember.rfp_id == rfp.id)
        .order_by(RfpMember.role, func.lower(User.display_name))
    ).all()
    uploader = aliased(User)
    files = db.execute(
        select(RfpFile, uploader.display_name)
        .outerjoin(uploader, uploader.id == RfpFile.uploaded_by)
        .where(RfpFile.rfp_id == rfp.id, RfpFile.removed_at.is_(None))
        .order_by(RfpFile.role != "main", RfpFile.created_at)
    ).all()
    return RfpDetail(
        **item.model_dump(),
        vertical=rfp.vertical,
        tender_type=rfp.tender_type,
        brief=rfp.brief,
        outcome_reason=rfp.outcome_reason,
        submitted_at=rfp.submitted_at,
        version=rfp.version,
        members=[MemberOut(user=_brief(u), role=m.role, added_at=m.added_at) for m, u in members],
        files=[file_out(f, name) for f, name in files],
        capabilities=capabilities(principal, rfp),
    )


def file_out(f: RfpFile, uploader_name: str | None) -> RfpFileOut:
    return RfpFileOut(
        id=str(f.id),
        role=f.role,
        filename=f.filename,
        file_type=f.file_type,
        content_type=f.content_type,
        size_bytes=f.size_bytes,
        sha256=f.sha256,
        scan_status=f.scan_status,
        include_in_extraction=f.include_in_extraction,
        note=f.note,
        superseded_at=f.superseded_at,
        uploaded_by_name=uploader_name,
        created_at=f.created_at,
        downloadable=is_downloadable(f),
        parent_file_id=str(f.parent_file_id) if f.parent_file_id else None,
        parse_status=f.parse_status,
        parse_error=f.parse_error,
        page_count=f.page_count,
        ocr_pages=f.ocr_pages,
        flags={k: v for k, v in (f.flags or {}).items() if k != "depth"},
        explainer=f.explainer,
        explainer_source=f.explainer_source,
        explainer_confirmed=f.explainer_confirmed_at is not None,
    )


# ------------------------------------------------------------------ commands


def create_rfp(
    db: Session,
    principal: Principal,
    settings: Settings,
    storage: Storage,
    body: RfpCreate,
    files: list[IncomingFile],
) -> tuple[RfpDetail, list[FileRejection]]:
    principal.require("create_rfp")
    if len(files) > settings.max_files_per_request:
        raise AppError(
            f"At most {settings.max_files_per_request} files can be uploaded at once.", code="too_many_files"
        )
    if files and body.main_file_index >= len(files):
        raise AppError("The main document index does not match an uploaded file.", code="invalid_main_file")
    domain = _domain_for_code(db, principal, body.business_domain)
    owner_id = _parse_uuid(body.owner_id, "owner") or principal.user_id
    owner = _user_in_domain(db, principal.tenant_id, owner_id, domain.id)

    rfp = Rfp(
        tenant_id=principal.tenant_id,
        business_domain_id=domain.id,
        title=body.title,
        customer=body.customer,
        vertical=body.vertical,
        reference_number=body.reference_number,
        tender_type=body.tender_type,
        brief=body.brief,
        due_at=body.due_at,
        owner_user_id=owner.id,
        status="new",
        created_by=principal.user_id,
        updated_by=principal.user_id,
    )
    db.add(rfp)
    db.flush()
    db.add(RfpMember(rfp_id=rfp.id, user_id=owner.id, role="owner", added_by=principal.user_id))

    rejected: list[Rejection] = []
    stored: list[RfpFile] = []
    if files:
        main = files[body.main_file_index]
        include = set(body.include_in_extraction)
        # Validate and store the main document first: if it is rejected, nothing is created or stored.
        main_stored, main_rejected = store_many(
            db,
            storage,
            settings,
            rfp_id=rfp.id,
            files=[main],
            roles=["main"],
            include={0},
            uploaded_by=principal.user_id,
        )
        if main_rejected:
            db.rollback()
            r = main_rejected[0]
            raise AppError(
                f"The main document could not be accepted: {r.reason}",
                code="main_file_rejected",
                extra={"rejectedFiles": [{"filename": r.filename, "reason": r.reason}]},
            )
        others = [(i, f) for i, f in enumerate(files) if i != body.main_file_index]
        more, rejected = store_many(
            db,
            storage,
            settings,
            rfp_id=rfp.id,
            files=[f for _, f in others],
            roles=["tender_file"] * len(others),
            include={k for k, (i, _) in enumerate(others) if i in include},
            uploaded_by=principal.user_id,
        )
        stored = main_stored + more

    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="rfp.create",
        entity_type="rfp",
        entity_id=rfp.id,
        business_domain_id=domain.id,
        after={**_snapshot(rfp), "domain": domain.code, "files": [f.filename for f in stored]},
    )
    for r in rejected:
        audit.record(
            db,
            tenant_id=principal.tenant_id,
            actor=principal,
            action="rfp.file_rejected",
            entity_type="rfp",
            entity_id=rfp.id,
            business_domain_id=domain.id,
            after={"filename": r.filename, "reason": r.reason},
        )
    db.commit()
    return detail(db, principal, rfp.id), [FileRejection(filename=r.filename, reason=r.reason) for r in rejected]


def update_rfp(
    db: Session, principal: Principal, rfp_id: uuid.UUID, body: RfpUpdate, expected_version: int | None
) -> RfpDetail:
    rfp = access.get_visible_rfp(db, principal, rfp_id, for_update=True)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    if expected_version is not None and expected_version != rfp.version:
        raise PreconditionFailed()
    before = _snapshot(rfp)
    changes = body.model_dump(exclude_unset=True)
    if "title" in changes:
        title = (changes["title"] or "").strip()
        if not title:
            raise AppError("Title is required.", code="title_required")
        rfp.title = title
    for field in ("customer", "vertical", "reference_number", "tender_type", "brief", "due_at"):
        if field in changes:
            setattr(rfp, field, changes[field])
    if changes.get("owner_id"):
        new_owner = _user_in_domain(
            db,
            principal.tenant_id,
            _parse_uuid(changes["owner_id"], "owner"),  # type: ignore[arg-type]
            rfp.business_domain_id,
        )
        if new_owner.id != rfp.owner_user_id:
            _set_owner(db, rfp, new_owner.id, principal)
    after = _snapshot(rfp)
    if after != before:
        rfp.version += 1
        rfp.updated_by = principal.user_id
        rfp.updated_at = utcnow()
        diff = {k for k in after if after[k] != before[k]}
        audit.record(
            db,
            tenant_id=principal.tenant_id,
            actor=principal,
            action="rfp.update",
            entity_type="rfp",
            entity_id=rfp.id,
            business_domain_id=rfp.business_domain_id,
            before={k: before[k] for k in diff},
            after={k: after[k] for k in diff},
        )
    db.commit()
    return detail(db, principal, rfp.id)


def _set_owner(db: Session, rfp: Rfp, new_owner_id: uuid.UUID, principal: Principal) -> None:
    db.query(RfpMember).filter(RfpMember.rfp_id == rfp.id, RfpMember.role == "owner").delete()
    db.query(RfpMember).filter(RfpMember.rfp_id == rfp.id, RfpMember.user_id == new_owner_id).delete()
    db.flush()
    db.add(RfpMember(rfp_id=rfp.id, user_id=new_owner_id, role="owner", added_by=principal.user_id))
    rfp.owner_user_id = new_owner_id


def set_archived(db: Session, principal: Principal, rfp_id: uuid.UUID, archived: bool) -> RfpDetail:
    rfp = access.get_visible_rfp(db, principal, rfp_id, for_update=True)
    access.require_manage(principal, rfp)
    if (rfp.archived_at is not None) == archived:
        return detail(db, principal, rfp.id)
    rfp.archived_at = utcnow() if archived else None
    rfp.archived_by = principal.user_id if archived else None
    rfp.version += 1
    rfp.updated_at = utcnow()
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="rfp.archive" if archived else "rfp.restore",
        entity_type="rfp",
        entity_id=rfp.id,
        business_domain_id=rfp.business_domain_id,
    )
    db.commit()
    return detail(db, principal, rfp.id)


def transition(db: Session, principal: Principal, rfp_id: uuid.UUID, target: str) -> RfpDetail:
    rfp = access.get_visible_rfp(db, principal, rfp_id, for_update=True)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    ensure_transition(rfp.status, target, by_user=True)
    before = rfp.status
    rfp.status = target
    if target == "submitted":
        rfp.submitted_at = utcnow()
    rfp.version += 1
    rfp.updated_at = utcnow()
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="rfp.transition",
        entity_type="rfp",
        entity_id=rfp.id,
        business_domain_id=rfp.business_domain_id,
        before={"status": before},
        after={"status": target},
    )
    db.commit()
    return detail(db, principal, rfp.id)


def record_outcome(db: Session, principal: Principal, rfp_id: uuid.UUID, outcome: str, reason: str | None) -> RfpDetail:
    rfp = access.get_visible_rfp(db, principal, rfp_id, for_update=True)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    if rfp.status != "submitted":
        raise Conflict("An outcome can only be recorded after the RFP has been submitted.", code="not_submitted")
    before = {"outcome": rfp.outcome, "reason": rfp.outcome_reason}
    rfp.outcome, rfp.outcome_reason, rfp.outcome_at = outcome, (reason or None), utcnow()
    rfp.version += 1
    rfp.updated_at = utcnow()
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="rfp.outcome",
        entity_type="rfp",
        entity_id=rfp.id,
        business_domain_id=rfp.business_domain_id,
        before=before,
        after={"outcome": outcome, "reason": rfp.outcome_reason},
    )
    db.commit()
    return detail(db, principal, rfp.id)


# ------------------------------------------------------------------ team


def add_member(db: Session, principal: Principal, rfp_id: uuid.UUID, user_id: str, role: str) -> RfpDetail:
    rfp = access.get_visible_rfp(db, principal, rfp_id, for_update=True)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    user = _user_in_domain(db, principal.tenant_id, _parse_uuid(user_id, "user"), rfp.business_domain_id)  # type: ignore[arg-type]
    if user.id == rfp.owner_user_id:
        raise Conflict("This user is already the RFP owner.", code="already_owner")
    existing = db.get(RfpMember, (rfp.id, user.id))
    before = existing.role if existing else None
    if existing:
        existing.role = role
    else:
        db.add(RfpMember(rfp_id=rfp.id, user_id=user.id, role=role, added_by=principal.user_id))
    if before != role:
        rfp.updated_at = utcnow()
        audit.record(
            db,
            tenant_id=principal.tenant_id,
            actor=principal,
            action="rfp.member_set",
            entity_type="rfp",
            entity_id=rfp.id,
            business_domain_id=rfp.business_domain_id,
            before={"user": str(user.id), "role": before},
            after={"user": str(user.id), "role": role},
        )
    db.commit()
    return detail(db, principal, rfp.id)


def remove_member(db: Session, principal: Principal, rfp_id: uuid.UUID, user_id: uuid.UUID) -> RfpDetail:
    rfp = access.get_visible_rfp(db, principal, rfp_id, for_update=True)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    if user_id == rfp.owner_user_id:
        raise Conflict("The owner cannot be removed. Assign a new owner instead.", code="owner_required")
    member = db.get(RfpMember, (rfp.id, user_id))
    if member is None:
        raise NotFound()
    db.delete(member)
    rfp.updated_at = utcnow()
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="rfp.member_remove",
        entity_type="rfp",
        entity_id=rfp.id,
        business_domain_id=rfp.business_domain_id,
        before={"user": str(user_id), "role": member.role},
    )
    db.commit()
    return detail(db, principal, rfp.id)


def assignable_users(db: Session, principal: Principal, domain_code: str) -> list[AssignableUser]:
    domain = _domain_for_code(db, principal, domain_code)
    rows = (
        db.execute(
            select(User)
            .join(DomainMembership, DomainMembership.user_id == User.id)
            .where(
                User.tenant_id == principal.tenant_id,
                User.is_active.is_(True),
                DomainMembership.business_domain_id == domain.id,
            )
            .order_by(func.lower(User.display_name))
        )
        .scalars()
        .all()
    )
    return [AssignableUser(id=str(u.id), display_name=u.display_name, email=u.email, role=u.role.key) for u in rows]


# ------------------------------------------------------------------ files


def add_files(
    db: Session,
    principal: Principal,
    settings: Settings,
    storage: Storage,
    rfp_id: uuid.UUID,
    files: list[IncomingFile],
    role: str,
    include: bool,
) -> tuple[list[RfpFileOut], list[FileRejection]]:
    rfp = access.get_visible_rfp(db, principal, rfp_id, for_update=True)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    if not files:
        raise AppError("Choose at least one file.", code="no_files")
    if len(files) > settings.max_files_per_request:
        raise AppError(
            f"At most {settings.max_files_per_request} files can be uploaded at once.", code="too_many_files"
        )
    has_main = (
        db.execute(
            select(RfpFile.id).where(RfpFile.rfp_id == rfp.id, RfpFile.role == "main", RfpFile.removed_at.is_(None))
        ).first()
        is not None
    )
    roles = [role] * len(files)
    if not has_main:
        roles[0] = "main"  # an RFP created without files gets its first upload as the main document
    stored, rejected = store_many(
        db,
        storage,
        settings,
        rfp_id=rfp.id,
        files=files,
        roles=roles,
        include=set(range(len(files))) if include else set(),
        uploaded_by=principal.user_id,
    )
    for f in stored:
        audit.record(
            db,
            tenant_id=principal.tenant_id,
            actor=principal,
            action="rfp.file_add",
            entity_type="rfp",
            entity_id=rfp.id,
            business_domain_id=rfp.business_domain_id,
            after={"file": str(f.id), "filename": f.filename, "role": f.role, "scan": f.scan_status},
        )
    for r in rejected:
        audit.record(
            db,
            tenant_id=principal.tenant_id,
            actor=principal,
            action="rfp.file_rejected",
            entity_type="rfp",
            entity_id=rfp.id,
            business_domain_id=rfp.business_domain_id,
            after={"filename": r.filename, "reason": r.reason},
        )
    if stored:
        rfp.updated_at = utcnow()
    db.commit()
    names = {principal.user_id: principal.display_name}
    return (
        [file_out(f, names.get(f.uploaded_by)) for f in stored],
        [FileRejection(filename=r.filename, reason=r.reason) for r in rejected],
    )


def _visible_file(db: Session, principal: Principal, rfp_id: uuid.UUID, file_id: uuid.UUID) -> tuple[Rfp, RfpFile]:
    rfp = access.get_visible_rfp(db, principal, rfp_id)
    f = db.get(RfpFile, file_id)
    if f is None or f.rfp_id != rfp.id or f.removed_at is not None:
        raise NotFound()
    return rfp, f


def update_file(
    db: Session, principal: Principal, rfp_id: uuid.UUID, file_id: uuid.UUID, changes: dict[str, Any]
) -> RfpFileOut:
    rfp, f = _visible_file(db, principal, rfp_id, file_id)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    before = {
        "role": f.role,
        "include_in_extraction": f.include_in_extraction,
        "note": f.note,
        "superseded": f.superseded_at is not None,
        "explainer": f.explainer,
        "explainer_confirmed": f.explainer_confirmed_at is not None,
    }
    if f.role == "main" and ("role" in changes or changes.get("superseded")):
        raise Conflict("The main document is locked. Its role cannot be changed.", code="main_file_locked")
    if changes.get("role"):
        f.role = changes["role"]
    if "include_in_extraction" in changes and changes["include_in_extraction"] is not None:
        f.include_in_extraction = bool(changes["include_in_extraction"]) or f.role == "main"
    if "note" in changes:
        f.note = (changes["note"] or "").strip() or None
    if "superseded" in changes and changes["superseded"] is not None:
        f.superseded_at = utcnow() if changes["superseded"] else None
        f.superseded_by = principal.user_id if changes["superseded"] else None
    if changes.get("explainer") is not None:
        f.explainer = changes["explainer"].strip() or None
        f.explainer_source = "human" if f.explainer else None
        f.explainer_confirmed_at = utcnow() if f.explainer else None
        f.explainer_confirmed_by = principal.user_id if f.explainer else None
    elif changes.get("confirm_explainer") and f.explainer:
        f.explainer_confirmed_at = utcnow()
        f.explainer_confirmed_by = principal.user_id
    after = {
        "role": f.role,
        "include_in_extraction": f.include_in_extraction,
        "note": f.note,
        "superseded": f.superseded_at is not None,
        "explainer": f.explainer,
        "explainer_confirmed": f.explainer_confirmed_at is not None,
    }
    if after != before:
        rfp.updated_at = utcnow()
        audit.record(
            db,
            tenant_id=principal.tenant_id,
            actor=principal,
            action="rfp.file_update",
            entity_type="rfp",
            entity_id=rfp.id,
            business_domain_id=rfp.business_domain_id,
            before={"file": str(f.id), **before},
            after={"file": str(f.id), **after},
        )
    db.commit()
    uploader = db.get(User, f.uploaded_by)
    return file_out(f, uploader.display_name if uploader else None)


def remove_file(db: Session, principal: Principal, rfp_id: uuid.UUID, file_id: uuid.UUID) -> None:
    rfp, f = _visible_file(db, principal, rfp_id, file_id)
    access.require_manage(principal, rfp)
    access.require_not_archived(rfp)
    if f.role == "main":
        raise Conflict("The main document is locked and cannot be removed.", code="main_file_locked")
    f.removed_at = utcnow()
    f.removed_by = principal.user_id
    rfp.updated_at = utcnow()
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="rfp.file_remove",
        entity_type="rfp",
        entity_id=rfp.id,
        business_domain_id=rfp.business_domain_id,
        before={"file": str(f.id), "filename": f.filename, "role": f.role},
    )
    db.commit()


def file_for_download(db: Session, principal: Principal, rfp_id: uuid.UUID, file_id: uuid.UUID) -> RfpFile:
    rfp, f = _visible_file(db, principal, rfp_id, file_id)
    if not is_downloadable(f):
        raise Conflict("This file is not available for download (malware scan not passed).", code="file_unavailable")
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="rfp.file_download",
        entity_type="rfp",
        entity_id=rfp.id,
        business_domain_id=rfp.business_domain_id,
        after={"file": str(f.id)},
    )
    db.commit()
    return f
