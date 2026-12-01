"""Safe unpacking of archives and e-mails into child files.

ZIP limits (all configurable): member count, total uncompressed size, per-member compression ratio, nesting
depth; absolute paths, ``..`` traversal and symlinks are rejected; encrypted members are skipped. E-mails
(.eml via the standard library, Outlook .msg via ``olefile``, BSD-licensed - the GPL ``extract-msg`` package is
deliberately not used) yield a body page plus their attachments.
"""

from __future__ import annotations

import email
import email.policy
import io
import stat
import zipfile
from dataclasses import dataclass, field
from typing import BinaryIO

from yrfp.core.config import Settings
from yrfp.ingestion.parsers import decode_text


@dataclass
class Member:
    name: str
    data: bytes


@dataclass
class UnpackResult:
    members: list[Member] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)
    body_text: str | None = None  # e-mail body


class UnpackError(Exception):
    pass


def unpack_zip(stream: BinaryIO, settings: Settings) -> UnpackResult:
    stream.seek(0)
    try:
        zf = zipfile.ZipFile(stream)
    except zipfile.BadZipFile as exc:
        raise UnpackError("The ZIP archive is damaged.") from exc
    result = UnpackResult()
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > settings.unpack_max_members:
        raise UnpackError(f"The archive has more than {settings.unpack_max_members} files.")
    total = 0
    for info in infos:
        name = info.filename.replace("\\", "/")
        unix_mode = info.external_attr >> 16
        if name.startswith("/") or ".." in name.split("/") or (unix_mode and stat.S_ISLNK(unix_mode)):
            result.skipped.append({"name": name, "reason": "unsafe path"})
            continue
        if info.flag_bits & 0x1:
            result.skipped.append({"name": name, "reason": "encrypted"})
            continue
        if info.compress_size and info.file_size / max(info.compress_size, 1) > settings.unpack_max_ratio:
            raise UnpackError("The archive looks like a decompression bomb and was not unpacked.")
        total += info.file_size
        if total > settings.unpack_max_total_bytes:
            raise UnpackError("The archive is too large when unpacked.")
        with zf.open(info) as fh:
            data = fh.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            result.skipped.append({"name": name, "reason": "too large"})
            continue
        result.members.append(Member(name.split("/")[-1], data))
    return result


def unpack_eml(stream: BinaryIO) -> UnpackResult:
    stream.seek(0)
    msg = email.message_from_bytes(stream.read(), policy=email.policy.default)
    result = UnpackResult()
    header = "\n".join(f"{h}: {msg[h]}" for h in ("Subject", "Date") if msg[h])
    body_part = msg.get_body(preferencelist=("plain", "html"))
    body = ""
    if body_part is not None:
        body = body_part.get_content()
        if body_part.get_content_type() == "text/html":
            import re

            body = re.sub(r"<[^>]+>", " ", body)
    result.body_text = f"{header}\n\n{body}".strip()
    for part in msg.iter_attachments():
        name = part.get_filename() or "attachment"
        payload = part.get_payload(decode=True)
        if isinstance(payload, bytes) and payload:
            result.members.append(Member(name, payload))
    return result


def _ole_string(ole: object, path: str) -> str | None:
    """Read a MAPI string property stream (UTF-16 '001F' or 8-bit '001E')."""
    for suffix, enc in (("001F", "utf-16-le"), ("001E", "cp1252")):
        stream_name = f"{path}{suffix}"
        if ole.exists(stream_name):  # type: ignore[attr-defined]
            return ole.openstream(stream_name).read().decode(enc, "replace").rstrip("\x00")  # type: ignore[attr-defined, no-any-return]
    return None


def unpack_msg(stream: BinaryIO, ole_factory: object | None = None) -> UnpackResult:
    """Outlook .msg: subject + plain-text body + attachments (MAPI properties 0x0037, 0x1000, 0x3701, 0x3707)."""
    import olefile

    stream.seek(0)
    factory = ole_factory or olefile.OleFileIO
    try:
        ole = factory(io.BytesIO(stream.read()))  # type: ignore[operator]
    except Exception as exc:
        raise UnpackError("The Outlook message could not be read.") from exc
    result = UnpackResult()
    try:
        subject = _ole_string(ole, "__substg1.0_0037") or ""
        body = _ole_string(ole, "__substg1.0_1000") or ""
        result.body_text = (f"Subject: {subject}\n\n{body}" if subject else body).strip()
        attach_dirs = sorted({e[0] for e in ole.listdir() if e and e[0].startswith("__attach_version1.0_")})
        for d in attach_dirs:
            name = (
                _ole_string(ole, f"{d}/__substg1.0_3707") or _ole_string(ole, f"{d}/__substg1.0_3704") or "attachment"
            )
            data_stream = f"{d}/__substg1.0_37010102"
            if ole.exists(data_stream):
                result.members.append(Member(name, ole.openstream(data_stream).read()))
            else:
                result.skipped.append({"name": name, "reason": "embedded message or link (not extracted)"})
    finally:
        ole.close()
    return result


def body_page_text(text: str | None) -> str:
    return (text or "").strip()


__all__ = ["Member", "UnpackError", "UnpackResult", "decode_text", "unpack_eml", "unpack_msg", "unpack_zip"]
