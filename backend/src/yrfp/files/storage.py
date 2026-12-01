"""Binary object storage.

Objects are addressed by opaque, server-generated keys (never by user-supplied file names), so path traversal
through file names is impossible. ``LocalStorage`` is used for development, tests and single-node pilots;
an S3/Azure Blob adapter implementing the same protocol is required before multi-node production
(tracked in docs/DECISIONS.md, D-016).
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO, Protocol

from yrfp.core.config import Settings

_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9/_-]{10,200}$")
CHUNK = 1024 * 1024


class Storage(Protocol):
    def put(self, key: str, data: BinaryIO) -> None: ...
    def open(self, key: str) -> BinaryIO: ...
    def iter_bytes(self, key: str) -> Iterator[bytes]: ...
    def exists(self, key: str) -> bool: ...


def new_key(prefix: str) -> str:
    """Opaque storage key, e.g. ``rfp/<uuid>/7f3a...``."""
    return f"{prefix}/{secrets.token_hex(16)}"


class LocalStorage:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        if not _KEY_RE.match(key) or ".." in key:
            raise ValueError("invalid storage key")
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise ValueError("invalid storage key")
        return path

    def put(self, key: str, data: BinaryIO) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".partial")
        with tmp.open("wb") as out:
            while chunk := data.read(CHUNK):
                out.write(chunk)
        tmp.replace(path)

    def open(self, key: str) -> BinaryIO:
        return self._path(key).open("rb")

    def iter_bytes(self, key: str) -> Iterator[bytes]:
        with self.open(key) as f:
            while chunk := f.read(CHUNK):
                yield chunk

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()


_storage: Storage | None = None


def get_storage(settings: Settings) -> Storage:
    global _storage
    if _storage is None:
        _storage = LocalStorage(settings.storage_dir)
    return _storage


def set_storage(storage: Storage | None) -> None:
    """Test hook."""
    global _storage
    _storage = storage
