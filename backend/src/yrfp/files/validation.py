"""Upload validation by content (magic bytes), not by the client's declared type.

The detected type must be on the allow-list AND agree with the file extension. Anything else is rejected,
including executables renamed to .pdf. Deeper inspection (archive bombs, macros, unpacking) happens in the
Phase 3 ingestion pipeline before any file is parsed.
"""

from __future__ import annotations

import re
import unicodedata
import zipfile
from dataclasses import dataclass
from typing import BinaryIO

OLE2 = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP = b"PK\x03\x04"


@dataclass(frozen=True)
class FileKind:
    file_type: str
    content_type: str


# extension -> (family, content type)
ALLOWED: dict[str, FileKind] = {
    "pdf": FileKind("pdf", "application/pdf"),
    "docx": FileKind("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "xlsx": FileKind("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "pptx": FileKind("pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    "doc": FileKind("doc", "application/msword"),
    "xls": FileKind("xls", "application/vnd.ms-excel"),
    "msg": FileKind("msg", "application/vnd.ms-outlook"),
    "zip": FileKind("zip", "application/zip"),
    "txt": FileKind("txt", "text/plain"),
    "md": FileKind("md", "text/markdown"),
    "csv": FileKind("csv", "text/csv"),
    "eml": FileKind("eml", "message/rfc822"),
}

_OOXML_PART = {"docx": "word/", "xlsx": "xl/", "pptx": "ppt/"}
_TEXT_TYPES = {"txt", "md", "csv", "eml"}
_OLE_TYPES = {"doc", "xls", "msg"}


class UploadRejected(ValueError):
    pass


def safe_filename(name: str) -> str:
    """Display-only file name: strips paths and control characters; never used to build storage paths."""
    name = unicodedata.normalize("NFC", name or "").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip().strip(".")
    return (name or "file")[:200]


def extension(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def detect(filename: str, stream: BinaryIO) -> FileKind:
    """Return the allowed kind for this file or raise UploadRejected. ``stream`` must be seekable."""
    stream.seek(0)
    head = stream.read(8192)
    stream.seek(0)
    ext = extension(filename)
    kind = ALLOWED.get(ext)
    if kind is None:
        raise UploadRejected(f"File type '.{ext or '?'}' is not allowed.")

    if ext == "pdf":
        if b"%PDF-" not in head[:1024]:
            raise UploadRejected("The file is not a valid PDF.")
    elif ext in _OOXML_PART or ext == "zip":
        if not head.startswith(ZIP):
            raise UploadRejected(f"The file is not a valid .{ext} file.")
        if ext in _OOXML_PART:
            try:
                with zipfile.ZipFile(stream) as zf:
                    names = zf.namelist()
            except zipfile.BadZipFile as exc:
                raise UploadRejected(f"The file is not a valid .{ext} file.") from exc
            finally:
                stream.seek(0)
            if "[Content_Types].xml" not in names or not any(n.startswith(_OOXML_PART[ext]) for n in names):
                raise UploadRejected(f"The file is not a valid .{ext} file.")
            if any(n.lower().endswith("vbaproject.bin") for n in names):
                raise UploadRejected("Macro-enabled Office documents are not accepted.")
    elif ext in _OLE_TYPES:
        if not head.startswith(OLE2):
            raise UploadRejected(f"The file is not a valid .{ext} file.")
    elif ext in _TEXT_TYPES:
        if b"\x00" in head:
            raise UploadRejected("Text files must not contain binary data.")
        try:
            head.decode("utf-8")
        except UnicodeDecodeError:
            try:
                head.decode("cp1252")
            except UnicodeDecodeError as exc:
                raise UploadRejected("Text files must be UTF-8 or Windows-1252 encoded.") from exc
    return kind
