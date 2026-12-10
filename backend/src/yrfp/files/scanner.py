"""Malware scanning via ClamAV's clamd INSTREAM protocol (TCP).

Fail closed: if the scanner cannot be reached the file is stored with ``scan_status='failed'`` and cannot be
downloaded or processed. With ``YRFP_VIRUS_SCAN=off`` (dev/test only - refused in staging/prod) files are
marked ``skipped``.
"""

from __future__ import annotations

import socket
import struct
import time
from typing import BinaryIO, Literal

from yrfp.core.config import Settings

ScanResult = Literal["clean", "infected", "failed", "skipped"]
_CHUNK = 64 * 1024


def scan(stream: BinaryIO, settings: Settings) -> tuple[ScanResult, str | None]:
    """Scan a seekable stream. Returns (status, signature-or-error). Rewinds the stream afterwards.

    A scanner that cannot be reached or gives no verdict (busy, restarting, reloading signatures) is tried again
    ``clamav_retries`` times before the result is "failed". An "infected" verdict is never retried."""
    if settings.virus_scan == "off":
        return "skipped", None
    result: tuple[ScanResult, str | None] = ("failed", None)
    for attempt in range(max(0, settings.clamav_retries) + 1):
        if attempt:
            time.sleep(settings.clamav_retry_seconds * attempt)
        result = _scan_once(stream, settings)
        if result[0] != "failed":
            return result
    return result


def _scan_once(stream: BinaryIO, settings: Settings) -> tuple[ScanResult, str | None]:
    stream.seek(0)
    try:
        with socket.create_connection(
            (settings.clamav_host, settings.clamav_port), timeout=settings.clamav_timeout_seconds
        ) as sock:
            sock.sendall(b"zINSTREAM\0")
            while chunk := stream.read(_CHUNK):
                sock.sendall(struct.pack("!I", len(chunk)) + chunk)
            sock.sendall(struct.pack("!I", 0))
            reply = b""
            while not reply.endswith(b"\0"):
                part = sock.recv(4096)
                if not part:
                    break
                reply += part
    except OSError as exc:
        return "failed", type(exc).__name__
    finally:
        stream.seek(0)

    text = reply.rstrip(b"\0").decode("utf-8", "replace")
    if text.endswith("OK"):
        return "clean", None
    if text.endswith("FOUND"):
        signature = text.split(":", 1)[-1].removesuffix("FOUND").strip()
        return "infected", signature[:200]
    return "failed", text[:200] or "empty reply"
