"""Storing uploaded tender files: validate by content, scan, hash, store under an opaque key."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from typing import BinaryIO

from sqlalchemy.orm import Session

from yrfp.core.config import Settings
from yrfp.files import scanner
from yrfp.files.storage import Storage, new_key
from yrfp.files.validation import UploadRejected, detect, safe_filename
from yrfp.models import RfpFile


@dataclass
class IncomingFile:
    filename: str
    stream: BinaryIO  # seekable (Starlette spools uploads to a temporary file)


@dataclass
class Rejection:
    filename: str
    reason: str


def _size(stream: BinaryIO) -> int:
    stream.seek(0, 2)
    size = stream.tell()
    stream.seek(0)
    return size


def _sha256(stream: BinaryIO) -> str:
    h = hashlib.sha256()
    stream.seek(0)
    while chunk := stream.read(1024 * 1024):
        h.update(chunk)
    stream.seek(0)
    return h.hexdigest()


def store_file(
    db: Session,
    storage: Storage,
    settings: Settings,
    *,
    rfp_id: uuid.UUID,
    incoming: IncomingFile,
    role: str,
    include_in_extraction: bool,
    uploaded_by: uuid.UUID,
) -> RfpFile:
    """Validate, scan and store one file. Raises UploadRejected with a user-facing reason."""
    name = safe_filename(incoming.filename)
    size = _size(incoming.stream)
    if size == 0:
        raise UploadRejected("The file is empty.")
    if size > settings.max_upload_bytes:
        raise UploadRejected(f"The file is larger than the {settings.max_upload_bytes // (1024 * 1024)} MB limit.")
    kind = detect(name, incoming.stream)
    status, detail = scanner.scan(incoming.stream, settings)
    if status == "infected":
        raise UploadRejected(f"The file was rejected by the malware scanner ({detail}).")

    key = new_key(f"rfp/{rfp_id}")
    storage.put(key, incoming.stream)
    record = RfpFile(
        rfp_id=rfp_id,
        role=role,
        filename=name,
        file_type=kind.file_type,
        content_type=kind.content_type,
        size_bytes=size,
        sha256=_sha256(incoming.stream),
        storage_key=key,
        scan_status=status,
        include_in_extraction=include_in_extraction or role == "main",
        uploaded_by=uploaded_by,
    )
    db.add(record)
    db.flush()
    return record


def store_many(
    db: Session,
    storage: Storage,
    settings: Settings,
    *,
    rfp_id: uuid.UUID,
    files: list[IncomingFile],
    roles: list[str],
    include: set[int],
    uploaded_by: uuid.UUID,
) -> tuple[list[RfpFile], list[Rejection]]:
    stored: list[RfpFile] = []
    rejected: list[Rejection] = []
    for i, (f, role) in enumerate(zip(files, roles, strict=True)):
        try:
            stored.append(
                store_file(
                    db,
                    storage,
                    settings,
                    rfp_id=rfp_id,
                    incoming=f,
                    role=role,
                    include_in_extraction=i in include,
                    uploaded_by=uploaded_by,
                )
            )
        except UploadRejected as exc:
            rejected.append(Rejection(safe_filename(f.filename), str(exc)))
    return stored, rejected


def is_downloadable(f: RfpFile) -> bool:
    return f.removed_at is None and f.scan_status in ("clean", "skipped")
