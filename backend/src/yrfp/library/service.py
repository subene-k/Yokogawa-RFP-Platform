"""Content Library (Emplay M12, Yokogawa domain separation). Permission rules, all server-side:

* **See / search**: items of the caller's domains plus SHARED items (SQL filter). Others are 404.
* **Upload**: into one of the caller's domains, as *draft*. Users with ``manage_library`` may approve on upload.
* **Curate** (approve, mark outdated, edit metadata and tags, proposal types, new version, archive, re-index,
  re-tag): ``manage_library`` in the item's domain; for a SHARED item also ``share_library_content``. The uploader
  may edit and archive their own *draft* item.
* **Share across domains**: ``share_library_content`` (Admin), reason required, audited.
* Only approved, indexed, non-archived, current versions are used for drafting and library matches.
"""

from __future__ import annotations

import io
import stat
import uuid
import zipfile
from collections import defaultdict
from collections.abc import Iterable
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import Select, delete, func, or_, select, update
from sqlalchemy.orm import Session

from yrfp.audit import service as audit
from yrfp.auth.principal import Principal
from yrfp.core.config import Settings
from yrfp.core.db import utcnow
from yrfp.core.errors import AppError, Conflict, Forbidden, NotFound, PreconditionFailed
from yrfp.core.schemas import Page
from yrfp.files import scanner
from yrfp.files.storage import Storage, new_key
from yrfp.files.validation import FileKind, UploadRejected, detect, extension, safe_filename
from yrfp.ingestion.unpack import UnpackError, unpack_eml, unpack_msg
from yrfp.library.schemas import (
    DimensionOut,
    FolderOut,
    GuidelineOut,
    ItemCapabilities,
    ItemUpdate,
    LibraryItemDetail,
    LibraryItemOut,
    LibraryPageOut,
    TagOut,
    TagValueOut,
    TypeOut,
    UploadResult,
    VersionOut,
)
from yrfp.models import (
    BusinessDomain,
    DomainGuideline,
    LibraryItem,
    LibraryItemProposalType,
    LibraryItemTag,
    LibraryPage,
    ProposalType,
    TagDimension,
    TagValue,
    User,
)
from yrfp.rfps.files import IncomingFile, _sha256, _size
from yrfp.rfps.schemas import UserBrief

LIBRARY_TYPES = frozenset(
    {"pdf", "docx", "xlsx", "pptx", "doc", "xls", "txt", "md", "csv", "msg", "eml", "html", "jpg", "png", "tif"}
)
# E-mails: the message body becomes an item and each attachment its own item in a sub-folder named after the message.
MESSAGE_TYPES = frozenset({"msg", "eml"})
# Inline images below this size in e-mails are logos / signatures, not content.
SMALL_EMAIL_IMAGE_BYTES = 30 * 1024
# Library-only formats (not accepted as RFP documents): images (read with OCR) and saved web pages. Checked by
# content (magic bytes), like every other upload.
_IMAGE_MAGIC = {
    "jpg": (b"\xff\xd8\xff",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "tif": (b"II*\x00", b"MM\x00*"),
}
_LIBRARY_EXTRA = {
    "jpg": FileKind("jpg", "image/jpeg"),
    "jpeg": FileKind("jpg", "image/jpeg"),
    "png": FileKind("png", "image/png"),
    "tif": FileKind("tif", "image/tiff"),
    "tiff": FileKind("tif", "image/tiff"),
    "html": FileKind("html", "text/html"),
    "htm": FileKind("html", "text/html"),
}


def detect_library(filename: str, data: io.BytesIO) -> FileKind:
    """``detect`` (allow-list + magic bytes) plus the library-only image and HTML formats."""
    kind = _LIBRARY_EXTRA.get(extension(filename))
    if kind is None:
        return detect(filename, data)
    data.seek(0)
    head = data.read(4096)
    data.seek(0)
    if kind.file_type in _IMAGE_MAGIC:
        if not head.startswith(_IMAGE_MAGIC[kind.file_type]):
            raise UploadRejected(f"The file is not a valid .{extension(filename)} image.")
    elif b"\x00" in head:
        raise UploadRejected("Text files must not contain binary data.")
    return kind


class Unprocessable(AppError):
    status_code = 422
    code = "unprocessable"


def _uuid(value: str | None, what: str = "id") -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise AppError(f"Invalid {what}.", code="invalid_id") from exc


def visible_filter(principal: Principal) -> Any:
    return (LibraryItem.tenant_id == principal.tenant_id) & or_(
        principal.domain_filter(LibraryItem.business_domain_id), LibraryItem.is_shared.is_(True)
    )


def get_item(db: Session, principal: Principal, item_id: uuid.UUID, *, lock: bool = False) -> LibraryItem:
    stmt = select(LibraryItem).where(LibraryItem.id == item_id, visible_filter(principal))
    if lock:
        stmt = stmt.with_for_update()
    item = db.execute(stmt).scalar_one_or_none()
    if item is None:
        raise NotFound()
    return item


def can_curate(principal: Principal, item: LibraryItem) -> bool:
    if not (principal.can("manage_library") and principal.has_domain(item.business_domain_id)):
        return False
    return not item.is_shared or principal.can("share_library_content")


def can_edit(principal: Principal, item: LibraryItem) -> bool:
    own_draft = item.created_by == principal.user_id and item.approval == "draft" and not item.is_shared
    return can_curate(principal, item) or own_draft


def _require(cond: bool, message: str, code: str) -> None:
    if not cond:
        raise Forbidden(message, code=code)


def _audit(db: Session, principal: Principal, item: LibraryItem, action: str, **kw: Any) -> None:
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action=action,
        entity_type="library_item",
        entity_id=item.id,
        business_domain_id=item.business_domain_id,
        request_id=principal.request_id,
        **kw,
    )


def _domain(db: Session, principal: Principal, code: str) -> BusinessDomain:
    d = db.execute(
        select(BusinessDomain).where(BusinessDomain.tenant_id == principal.tenant_id, BusinessDomain.code == code)
    ).scalar_one_or_none()
    if d is None or not principal.has_domain(d.id):
        raise AppError("Choose one of your business domains.", code="domain_not_allowed")
    return d


def _types(db: Session, principal: Principal, domain_id: uuid.UUID, codes: Iterable[str]) -> list[ProposalType]:
    wanted = list(dict.fromkeys(codes))
    rows = list(
        db.execute(
            select(ProposalType).where(ProposalType.tenant_id == principal.tenant_id, ProposalType.code.in_(wanted))
        ).scalars()
    )
    if len(rows) != len(wanted) or any(r.business_domain_id != domain_id for r in rows):
        raise AppError("Proposal types must belong to the item's domain.", code="invalid_proposal_type")
    return rows


# ---------------------------------------------------------------------------------------------- output


def _outs(db: Session, items: list[LibraryItem]) -> list[LibraryItemOut]:
    ids = [i.id for i in items]
    tags: dict[uuid.UUID, list[TagOut]] = defaultdict(list)
    types: dict[uuid.UUID, list[TypeOut]] = defaultdict(list)
    if ids:
        for item_id, vid, dkey, dlabel, value, src in db.execute(
            select(
                LibraryItemTag.item_id,
                TagValue.id,
                TagDimension.key,
                TagDimension.label,
                TagValue.value,
                LibraryItemTag.source,
            )
            .join(TagValue, TagValue.id == LibraryItemTag.tag_value_id)
            .join(TagDimension, TagDimension.id == TagValue.dimension_id)
            .where(LibraryItemTag.item_id.in_(ids))
            .order_by(TagDimension.sort_order)
        ).all():
            tags[item_id].append(TagOut(id=str(vid), dimension=dkey, dimension_label=dlabel, value=value, source=src))
        for item_id, code, name, src in db.execute(
            select(
                LibraryItemProposalType.item_id, ProposalType.code, ProposalType.name, LibraryItemProposalType.source
            )
            .join(ProposalType, ProposalType.id == LibraryItemProposalType.proposal_type_id)
            .where(LibraryItemProposalType.item_id.in_(ids))
            .order_by(ProposalType.sort_order)
        ).all():
            types[item_id].append(TypeOut(code=code, name=name, source=src))
    domains = {d.id: d.code for d in db.execute(select(BusinessDomain)).scalars()}
    users = {
        u.id: UserBrief(id=str(u.id), display_name=u.display_name, email=u.email)
        for u in db.execute(select(User).where(User.id.in_({i.created_by for i in items}))).scalars()
    }
    return [
        LibraryItemOut(
            id=str(i.id),
            name=i.name,
            kind=i.kind,
            source=i.source,
            folder=i.folder,
            filename=i.filename,
            file_type=i.file_type,
            size_bytes=i.size_bytes,
            domain_code=domains.get(i.business_domain_id, "?"),
            is_shared=i.is_shared,
            approval=i.approval,
            index_status=i.index_status,
            index_error=i.index_error,
            version_no=i.version_no,
            superseded=i.superseded_by_id is not None,
            archived=i.archived_at is not None,
            page_count=i.page_count,
            chunk_count=i.chunk_count,
            tags=tags.get(i.id, []),
            proposal_types=types.get(i.id, []),
            notes=i.notes,
            created_by=users.get(i.created_by),
            created_at=i.created_at,
            updated_at=i.updated_at,
            version=i.version,
        )
        for i in items
    ]


def detail(db: Session, principal: Principal, item_id: uuid.UUID) -> LibraryItemDetail:
    item = get_item(db, principal, item_id)
    base = _outs(db, [item])[0]
    root = item.root_id or item.id
    chain = list(
        db.execute(
            select(LibraryItem)
            .where(or_(LibraryItem.root_id == root, LibraryItem.id == root), visible_filter(principal))
            .order_by(LibraryItem.version_no.desc())
        ).scalars()
    )
    approver = db.get(User, item.approved_by) if item.approved_by else None
    return LibraryItemDetail(
        **base.model_dump(),
        shared_reason=item.shared_reason,
        approved_by=UserBrief(id=str(approver.id), display_name=approver.display_name, email=approver.email)
        if approver
        else None,
        approved_at=item.approved_at,
        embedding_model=item.embedding_model,
        ocr_pages=item.ocr_pages,
        body_text=item.body_text,
        source_rfp_id=str(item.source_rfp_id) if item.source_rfp_id else None,
        versions=[
            VersionOut(
                id=str(v.id), version_no=v.version_no, created_at=v.created_at, current=v.superseded_by_id is None
            )
            for v in chain
        ],
        capabilities=ItemCapabilities(
            can_edit=item.archived_at is None and can_edit(principal, item),
            can_approve=item.archived_at is None and can_curate(principal, item),
            can_share=item.archived_at is None
            and principal.can("share_library_content")
            and principal.has_domain(item.business_domain_id),
            can_archive=can_edit(principal, item),
        ),
    )


# ---------------------------------------------------------------------------------------------- listing


def list_items(
    db: Session,
    principal: Principal,
    *,
    q: str | None,
    domain: str | None,
    approval: str | None,
    tag: str | None,
    proposal_type: str | None,
    folder: str | None,
    include_archived: bool,
    include_old_versions: bool,
    page: int,
    page_size: int,
) -> Page[LibraryItemOut]:
    stmt: Select[Any] = select(LibraryItem).where(visible_filter(principal))
    if not include_archived:
        stmt = stmt.where(LibraryItem.archived_at.is_(None))
    if not include_old_versions:
        stmt = stmt.where(LibraryItem.superseded_by_id.is_(None))
    if domain == "SHARED":
        stmt = stmt.where(LibraryItem.is_shared.is_(True))
    elif domain:
        d = db.execute(
            select(BusinessDomain).where(BusinessDomain.tenant_id == principal.tenant_id, BusinessDomain.code == domain)
        ).scalar_one_or_none()
        stmt = stmt.where(LibraryItem.business_domain_id == (d.id if d else uuid.uuid4()))
    if approval:
        stmt = stmt.where(LibraryItem.approval == approval)
    if tag:
        stmt = stmt.where(
            LibraryItem.id.in_(select(LibraryItemTag.item_id).where(LibraryItemTag.tag_value_id == _uuid(tag, "tag")))
        )
    if proposal_type:
        stmt = stmt.where(
            LibraryItem.id.in_(
                select(LibraryItemProposalType.item_id)
                .join(ProposalType, ProposalType.id == LibraryItemProposalType.proposal_type_id)
                .where(ProposalType.code == proposal_type)
            )
        )
    if folder:
        f = _like(folder.strip("/"))
        stmt = stmt.where(or_(LibraryItem.folder == folder.strip("/"), LibraryItem.folder.ilike(f"{f}/%", escape="\\")))
    if q:
        term = f"%{_like(q)}%"
        stmt = stmt.where(
            or_(
                LibraryItem.name.ilike(term, escape="\\"),
                LibraryItem.filename.ilike(term, escape="\\"),
                LibraryItem.folder.ilike(term, escape="\\"),
            )
        )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = list(
        db.execute(
            stmt.order_by(LibraryItem.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        ).scalars()
    )
    return Page(items=_outs(db, rows), total=int(total), page=page, page_size=page_size)


def _like(text: str) -> str:
    """Escape LIKE wildcards so user input is matched literally."""
    return text.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")


def folders(db: Session, principal: Principal, domain: str | None = None) -> list[FolderOut]:
    """Every folder (and parent folder) of the items the caller can see, with item counts including sub-folders."""
    stmt = (
        select(LibraryItem.folder, func.count())
        .where(
            visible_filter(principal),
            LibraryItem.archived_at.is_(None),
            LibraryItem.superseded_by_id.is_(None),
            LibraryItem.folder.is_not(None),
        )
        .group_by(LibraryItem.folder)
    )
    if domain:
        d = db.execute(
            select(BusinessDomain).where(BusinessDomain.tenant_id == principal.tenant_id, BusinessDomain.code == domain)
        ).scalar_one_or_none()
        stmt = stmt.where(LibraryItem.business_domain_id == (d.id if d else uuid.uuid4()))
    counts: dict[str, int] = defaultdict(int)
    for path, n in db.execute(stmt).all():
        parts = [p for p in str(path).split("/") if p]
        for i in range(1, len(parts) + 1):
            counts["/".join(parts[:i])] += int(n)
    return [FolderOut(path=p, count=n) for p, n in sorted(counts.items(), key=lambda kv: kv[0].lower())]


# ---------------------------------------------------------------------------------------------- upload


def _store(
    db: Session,
    storage: Storage,
    settings: Settings,
    principal: Principal,
    *,
    domain: BusinessDomain,
    name: str,
    data: io.BytesIO,
    folder: str | None,
    source: str,
) -> LibraryItem:
    filename = safe_filename(name)
    size = _size(data)
    if size == 0:
        raise UploadRejected("The file is empty.")
    if size > settings.max_upload_bytes:
        raise UploadRejected(f"The file is larger than the {settings.max_upload_bytes // (1024 * 1024)} MB limit.")
    kind = detect_library(filename, data)
    if kind.file_type not in LIBRARY_TYPES:
        raise UploadRejected(f"Files of type .{kind.file_type} cannot be added to the library.")
    sha = _sha256(data)
    # Same rule as the unique key (tenant, domain, sha256): archived and older versions count too, otherwise the
    # insert fails and takes the whole upload batch down with it.
    dup = db.execute(
        select(LibraryItem.archived_at, LibraryItem.superseded_by_id).where(
            LibraryItem.tenant_id == principal.tenant_id,
            LibraryItem.business_domain_id == domain.id,
            LibraryItem.sha256 == sha,
        )
    ).first()
    if dup is not None:
        if dup.archived_at is not None:
            raise UploadRejected("This exact file is in the library as an archived item; restore it instead.")
        if dup.superseded_by_id is not None:
            raise UploadRejected("This exact file is an older version of a library item (duplicate skipped).")
        raise UploadRejected("This exact file is already in the library for this domain (duplicate skipped).")
    status, detail_text = scanner.scan(data, settings)
    if status == "infected":
        raise UploadRejected(f"The file was rejected by the malware scanner ({detail_text}).")
    key = new_key(f"library/{domain.code.lower()}")
    storage.put(key, data)
    item = LibraryItem(
        tenant_id=principal.tenant_id,
        business_domain_id=domain.id,
        name=PurePosixPath(filename).stem[:300] or filename,
        kind="document",
        source=source,
        folder=folder,
        filename=filename,
        file_type=kind.file_type,
        content_type=kind.content_type,
        size_bytes=size,
        sha256=sha,
        storage_key=key,
        scan_status=status,
        created_by=principal.user_id,
    )
    db.add(item)
    db.flush()
    return item


def upload(
    db: Session,
    storage: Storage,
    settings: Settings,
    principal: Principal,
    files: list[IncomingFile],
    *,
    domain_code: str,
    proposal_types: list[str],
    folder: str | None,
    notes: str | None,
    approve: bool,
    relative_paths: list[str] | None = None,
) -> tuple[UploadResult, list[uuid.UUID]]:
    """Single files, a folder (relative paths kept as folders) or ZIP archives (each member becomes an item)."""
    domain = _domain(db, principal, domain_code)
    types = _types(db, principal, domain.id, proposal_types)
    if approve and not principal.can("manage_library"):
        raise Forbidden("Only library curators can approve content.", code="cannot_approve")
    created: list[LibraryItem] = []
    rejected: list[dict[str, str]] = []

    def add(name: str, data: io.BytesIO, item_folder: str | None, source: str, expand: bool = True) -> None:
        try:
            item = _store(
                db,
                storage,
                settings,
                principal,
                domain=domain,
                name=name,
                data=data,
                folder=item_folder,
                source=source,
            )
        except UploadRejected as exc:
            rejected.append({"filename": safe_filename(name), "reason": str(exc)})
            return
        created.append(item)
        if expand and item.file_type in MESSAGE_TYPES:
            try:
                unpacked = unpack_msg(data) if item.file_type == "msg" else unpack_eml(data)
            except (UnpackError, ValueError) as exc:
                rejected.append({"filename": item.filename or name, "reason": f"Attachments not read ({exc})."})
                return
            sub = "/".join(x for x in (item_folder, item.name) if x)
            for m in unpacked.members:
                ext = extension(m.name)
                is_image = ext in _LIBRARY_EXTRA and _LIBRARY_EXTRA[ext].file_type in _IMAGE_MAGIC
                if is_image and len(m.data) < SMALL_EMAIL_IMAGE_BYTES:
                    reason = "Small image in an e-mail (logo or signature)."
                    rejected.append({"filename": safe_filename(m.name), "reason": reason})
                    continue
                if extension(m.name) in ("zip", "msg", "eml"):
                    rejected.append(
                        {
                            "filename": safe_filename(m.name),
                            "reason": "Archives or e-mails attached to an e-mail are "
                            "not unpacked; upload them separately.",
                        }
                    )
                    continue
                add(m.name, io.BytesIO(m.data), sub, "folder", expand=False)
            for s in unpacked.skipped:
                rejected.append({"filename": safe_filename(s["name"]), "reason": f"E-mail attachment: {s['reason']}."})

    for idx, f in enumerate(files):
        rel = (relative_paths or [])[idx] if relative_paths and idx < len(relative_paths) else ""
        rel_folder = str(PurePosixPath(rel).parent) if rel and "/" in rel else None
        item_folder = "/".join(x for x in (folder, rel_folder) if x) or None
        f.stream.seek(0)
        raw = f.stream.read()
        if f.filename.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    members = [m for m in z.infolist() if not m.is_dir()]
                    if len(members) > settings.unpack_max_members:
                        raise zipfile.BadZipFile("too many members")
                    total = 0
                    for m in members:
                        path = PurePosixPath(m.filename.replace("\\", "/"))
                        unix_mode = m.external_attr >> 16
                        if path.is_absolute() or ".." in path.parts or (unix_mode and stat.S_ISLNK(unix_mode)):
                            rejected.append({"filename": m.filename, "reason": "Unsafe path in the archive."})
                            continue
                        if m.flag_bits & 0x1:
                            rejected.append({"filename": m.filename, "reason": "Encrypted files are not accepted."})
                            continue
                        if m.compress_size and m.file_size / max(m.compress_size, 1) > settings.unpack_max_ratio:
                            raise zipfile.BadZipFile("it looks like a decompression bomb")
                        if m.file_size > settings.max_upload_bytes:
                            rejected.append({"filename": m.filename, "reason": "The file is too large."})
                            continue
                        total += m.file_size
                        if total > settings.unpack_max_total_bytes:
                            raise zipfile.BadZipFile("archive too large")
                        member_folder = "/".join(
                            x for x in (item_folder, PurePosixPath(f.filename).stem, str(path.parent)) if x and x != "."
                        )
                        add(path.name, io.BytesIO(z.read(m)), member_folder or None, "folder")
            except zipfile.BadZipFile as exc:
                rejected.append({"filename": f.filename, "reason": f"The archive could not be read ({exc})."})
            continue
        add(f.filename, io.BytesIO(raw), item_folder, "folder" if rel_folder else "upload")

    for item in created:
        item.notes = notes
        item.root_id = item.id
        for t in types:
            db.add(LibraryItemProposalType(item_id=item.id, proposal_type_id=t.id, source="human"))
        if approve:
            item.approval, item.approved_by, item.approved_at = "approved", principal.user_id, utcnow()
        _audit(db, principal, item, "library.upload", after={"name": item.name, "approved": approve})
    for r in rejected:
        audit.record(
            db,
            tenant_id=principal.tenant_id,
            actor=principal,
            action="library.upload_rejected",
            entity_type="library_item",
            business_domain_id=domain.id,
            after=r,
        )
    db.commit()
    return UploadResult(items=_outs(db, created), rejected=rejected), [i.id for i in created]


def new_version(
    db: Session, storage: Storage, settings: Settings, principal: Principal, item_id: uuid.UUID, f: IncomingFile
) -> tuple[LibraryItemOut, uuid.UUID]:
    old = get_item(db, principal, item_id, lock=True)
    _require(can_edit(principal, old), "You cannot change this library item.", "cannot_edit")
    if old.archived_at or old.superseded_by_id or old.kind != "document":
        raise Conflict("Only the current version of an active document can get a new version.", code="not_current")
    domain = db.get(BusinessDomain, old.business_domain_id)
    assert domain is not None
    f.stream.seek(0)
    try:
        item = _store(
            db,
            storage,
            settings,
            principal,
            domain=domain,
            name=f.filename,
            data=io.BytesIO(f.stream.read()),
            folder=old.folder,
            source=old.source,
        )
    except UploadRejected as exc:
        raise AppError(str(exc), code="upload_rejected") from exc
    item.name, item.notes, item.is_shared = old.name, old.notes, old.is_shared
    item.shared_reason, item.shared_by, item.shared_at = old.shared_reason, old.shared_by, old.shared_at
    item.version_no, item.root_id = old.version_no + 1, old.root_id or old.id
    old.superseded_by_id = item.id
    for t in db.execute(select(LibraryItemProposalType).where(LibraryItemProposalType.item_id == old.id)).scalars():
        db.add(LibraryItemProposalType(item_id=item.id, proposal_type_id=t.proposal_type_id, source=t.source))
    for tg in db.execute(
        select(LibraryItemTag).where(LibraryItemTag.item_id == old.id, LibraryItemTag.source == "human")
    ).scalars():
        db.add(LibraryItemTag(item_id=item.id, tag_value_id=tg.tag_value_id, source="human", added_by=tg.added_by))
    _audit(
        db, principal, item, "library.new_version", before={"previous": str(old.id)}, after={"version": item.version_no}
    )
    db.commit()
    return _outs(db, [item])[0], item.id


# ---------------------------------------------------------------------------------------------- curation


def update_item(
    db: Session, principal: Principal, item_id: uuid.UUID, body: ItemUpdate, expected_version: int | None
) -> LibraryItemDetail:
    item = get_item(db, principal, item_id, lock=True)
    if item.archived_at:
        raise Conflict("Restore the item before changing it.", code="item_archived")
    _require(can_edit(principal, item), "You cannot change this library item.", "cannot_edit")
    if expected_version is not None and expected_version != item.version:
        raise PreconditionFailed()
    changes = body.model_dump(exclude_unset=True)
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}
    for field in ("name", "notes", "folder"):
        if field in changes and changes[field] != getattr(item, field):
            before[field], after[field] = getattr(item, field), changes[field]
            setattr(item, field, changes[field])
    if "approval" in changes and changes["approval"] and changes["approval"] != item.approval:
        _require(can_curate(principal, item), "Only library curators can approve content.", "cannot_approve")
        if changes["approval"] == "approved" and item.index_status != "indexed":
            raise Conflict("Only indexed content can be approved.", code="not_indexed")
        before["approval"], after["approval"] = item.approval, changes["approval"]
        item.approval = changes["approval"]
        if item.approval == "approved":
            item.approved_by, item.approved_at = principal.user_id, utcnow()
    if changes.get("tag_value_ids") is not None:
        vids = [_uuid(v, "tag") for v in changes["tag_value_ids"]]
        rows = list(
            db.execute(
                select(TagValue, TagDimension)
                .join(TagDimension, TagDimension.id == TagValue.dimension_id)
                .where(
                    TagValue.id.in_(vids),
                    TagDimension.tenant_id == principal.tenant_id,
                    (TagValue.business_domain_id.is_(None)) | (TagValue.business_domain_id == item.business_domain_id),
                )
            ).all()
        )
        if len(rows) != len(set(vids)):
            raise AppError("Tags must come from the vocabulary of the item's domain.", code="invalid_tag")
        if len({d.key for _, d in rows}) != len(rows):
            raise AppError("Choose at most one value per tag dimension.", code="one_value_per_dimension")
        db.execute(delete(LibraryItemTag).where(LibraryItemTag.item_id == item.id))
        for v, _ in rows:
            db.add(LibraryItemTag(item_id=item.id, tag_value_id=v.id, source="human", added_by=principal.user_id))
        after["tags"] = sorted(v.value for v, _ in rows)
    if changes.get("proposal_types") is not None:
        types = _types(db, principal, item.business_domain_id, changes["proposal_types"])
        db.execute(delete(LibraryItemProposalType).where(LibraryItemProposalType.item_id == item.id))
        for t in types:
            db.add(LibraryItemProposalType(item_id=item.id, proposal_type_id=t.id, source="human"))
        after["proposal_types"] = [t.code for t in types]
    if after:
        item.version += 1
        item.updated_by = principal.user_id
        _audit(db, principal, item, "library.update", before=before or None, after=after)
    db.commit()
    return detail(db, principal, item.id)


def set_archived(db: Session, principal: Principal, item_id: uuid.UUID, archived: bool) -> LibraryItemDetail:
    item = get_item(db, principal, item_id, lock=True)
    _require(can_edit(principal, item), "You cannot archive this library item.", "cannot_edit")
    if archived and item.archived_at is None:
        item.archived_at, item.archived_by = utcnow(), principal.user_id
        _audit(db, principal, item, "library.archive")
    elif not archived and item.archived_at is not None:
        item.archived_at = item.archived_by = None
        _audit(db, principal, item, "library.restore")
    db.commit()
    return detail(db, principal, item.id)


def set_shared(
    db: Session, principal: Principal, item_id: uuid.UUID, shared: bool, reason: str | None
) -> LibraryItemDetail:
    item = get_item(db, principal, item_id, lock=True)
    _require(
        principal.can("share_library_content") and principal.has_domain(item.business_domain_id),
        "Only an administrator of the item's domain can share content across domains.",
        "cannot_share",
    )
    text = (reason or "").strip()
    if not text:
        raise Unprocessable("Give a reason for this change.", code="reason_required")
    if item.is_shared != shared:
        item.is_shared = shared
        item.shared_reason = text
        item.shared_by, item.shared_at = principal.user_id, utcnow()
        from yrfp.models import LibraryChunk

        db.execute(update(LibraryChunk).where(LibraryChunk.item_id == item.id).values(is_shared=shared))
        _audit(db, principal, item, "library.share" if shared else "library.unshare", after={"reason": text})
    db.commit()
    return detail(db, principal, item.id)


def page(db: Session, principal: Principal, item_id: uuid.UUID, page_no: int) -> LibraryPageOut:
    item = get_item(db, principal, item_id)
    p = db.execute(
        select(LibraryPage).where(LibraryPage.item_id == item.id, LibraryPage.page_no == page_no)
    ).scalar_one_or_none()
    if p is None:
        raise NotFound()
    return LibraryPageOut(
        item_id=str(item.id), page_no=p.page_no, page_count=item.page_count or 0, label=p.label, text=p.text
    )


# ---------------------------------------------------------------------------------------------- taxonomy, guidelines


def taxonomy(db: Session, principal: Principal, include_inactive: bool = False) -> list[DimensionOut]:
    domains = {d.id: d.code for d in db.execute(select(BusinessDomain)).scalars()}
    dims = list(
        db.execute(
            select(TagDimension).where(TagDimension.tenant_id == principal.tenant_id).order_by(TagDimension.sort_order)
        ).scalars()
    )
    out = []
    for d in dims:
        stmt = select(TagValue).where(TagValue.dimension_id == d.id).order_by(TagValue.sort_order, TagValue.value)
        if not include_inactive:
            stmt = stmt.where(TagValue.is_active.is_(True))
        values = [
            v
            for v in db.execute(stmt).scalars()
            if v.business_domain_id is None or principal.has_domain(v.business_domain_id)
        ]
        out.append(
            DimensionOut(
                key=d.key,
                label=d.label,
                values=[
                    TagValueOut(
                        id=str(v.id),
                        value=v.value,
                        domain_code=domains.get(v.business_domain_id) if v.business_domain_id else None,
                        is_active=v.is_active,
                    )
                    for v in values
                ],
            )
        )
    return out


def add_tag_value(db: Session, principal: Principal, key: str, value: str, domain: str | None) -> list[DimensionOut]:
    principal.require("manage_settings")
    dim = db.execute(
        select(TagDimension).where(TagDimension.tenant_id == principal.tenant_id, TagDimension.key == key)
    ).scalar_one_or_none()
    if dim is None:
        raise NotFound()
    domain_id = _domain(db, principal, domain).id if domain else None
    clean = value.strip()
    exists = db.execute(
        select(TagValue).where(
            TagValue.dimension_id == dim.id,
            TagValue.value == clean,
            TagValue.business_domain_id.is_(None) if domain_id is None else TagValue.business_domain_id == domain_id,
        )
    ).scalar_one_or_none()
    if exists is not None:
        exists.is_active = True
    else:
        db.add(TagValue(dimension_id=dim.id, business_domain_id=domain_id, value=clean, sort_order=999))
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="library.tag_value_add",
        entity_type="tag_value",
        after={"dimension": key, "value": clean, "domain": domain},
    )
    db.commit()
    return taxonomy(db, principal, include_inactive=True)


def set_tag_value_active(db: Session, principal: Principal, value_id: uuid.UUID, active: bool) -> list[DimensionOut]:
    """Deactivated values stay on items already tagged (shown as "outdated tag") but are no longer offered."""
    principal.require("manage_settings")
    v = db.get(TagValue, value_id)
    dim = db.get(TagDimension, v.dimension_id) if v else None
    if v is None or dim is None or dim.tenant_id != principal.tenant_id:
        raise NotFound()
    if v.is_active != active:
        v.is_active = active
        audit.record(
            db,
            tenant_id=principal.tenant_id,
            actor=principal,
            action="library.tag_value_active",
            entity_type="tag_value",
            entity_id=v.id,
            after={"value": v.value, "active": active},
        )
    db.commit()
    return taxonomy(db, principal, include_inactive=True)


def _guideline_out(
    db: Session,
    text: str,
    version: int,
    source: str,
    updated_at: Any,
    updated_by: uuid.UUID | None,
    can_edit_flag: bool,
) -> GuidelineOut:
    u = db.get(User, updated_by) if updated_by else None
    return GuidelineOut(
        text=text,
        version=version,
        source=source,
        updated_at=updated_at,
        updated_by=UserBrief(id=str(u.id), display_name=u.display_name, email=u.email) if u else None,
        can_edit=can_edit_flag,
    )


def get_domain_guideline(db: Session, principal: Principal, code: str) -> GuidelineOut:
    d = _domain(db, principal, code)
    g = db.get(DomainGuideline, d.id)
    return _guideline_out(
        db,
        g.text if g else "",
        g.version if g else 0,
        "domain_default",
        g.updated_at if g else None,
        g.updated_by if g else None,
        principal.can("manage_settings"),
    )


def set_domain_guideline(db: Session, principal: Principal, code: str, text: str) -> GuidelineOut:
    principal.require("manage_settings")
    d = _domain(db, principal, code)
    g = db.get(DomainGuideline, d.id) or DomainGuideline(
        business_domain_id=d.id, tenant_id=principal.tenant_id, version=0
    )
    db.add(g)
    g.text, g.version, g.updated_by = text.strip(), (g.version or 0) + 1, principal.user_id
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="library.domain_guideline",
        entity_type="domain",
        entity_id=d.id,
        business_domain_id=d.id,
        after={"version": g.version, "chars": len(g.text)},
    )
    db.commit()
    return get_domain_guideline(db, principal, code)
