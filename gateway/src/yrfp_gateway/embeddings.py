"""Embedding providers behind the gateway (Phase 5, decision D-048).

* ``LocalEmbedder`` calls the self-hosted embedder service (BAAI bge-m3, MIT licence, 1024 dimensions) on the
  internal network. Library and tender text never leaves our infrastructure for embeddings.
* ``MockEmbedder`` is a deterministic, dev/test-only stand-in: hashed word and word-pair features in 1024 dimensions,
  L2-normalised. Texts that share words get similar vectors, so search and retrieval can be tested without the model.
"""

from __future__ import annotations

import hashlib
import itertools
import math
import re
from typing import Protocol

import httpx

DIMENSIONS = 1024


class EmbedError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


class Embedder(Protocol):
    name: str
    model: str

    def embed(self, texts: list[str], purpose: str = "document") -> list[list[float]]: ...


_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    {"a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "is", "it", "of", "on", "or", "the"}
    | {"to", "with", "this", "that", "shall", "will"}
)


def mock_vector(text: str) -> list[float]:
    words = [w for w in _WORD.findall(text.lower()) if w not in _STOP]
    feats = words + [f"{a}_{b}" for a, b in itertools.pairwise(words)]
    vec = [0.0] * DIMENSIONS
    for f in feats:
        h = hashlib.blake2b(f.encode(), digest_size=8).digest()
        idx = int.from_bytes(h[:4], "big") % DIMENSIONS
        vec[idx] += 1.0 if h[4] % 2 == 0 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class MockEmbedder:
    name = "mock"
    model = "mock-embed-1024"

    def embed(self, texts: list[str], purpose: str = "document") -> list[list[float]]:
        return [mock_vector(t) for t in texts]


class LocalEmbedder:
    name = "local"

    def __init__(self, url: str, token: str, model: str = "bge-m3", client: httpx.Client | None = None) -> None:
        self.model = model
        self.client = client or httpx.Client(base_url=url, timeout=300.0)
        self.headers = {"Authorization": f"Bearer {token}"}

    def embed(self, texts: list[str], purpose: str = "document") -> list[list[float]]:
        try:
            r = self.client.post("/embed", json={"texts": texts, "purpose": purpose}, headers=self.headers)
        except httpx.HTTPError as exc:
            raise EmbedError(503, "embedder_unreachable", "The embedding service could not be reached.") from exc
        if r.status_code == 503:
            raise EmbedError(503, "embedder_loading", "The embedding model is still loading. Try again shortly.")
        if r.status_code != 200:
            raise EmbedError(502, "embedder_error", f"Embedding service error ({r.status_code}).")
        body = r.json()
        vectors = body.get("vectors") or []
        if len(vectors) != len(texts) or any(len(v) != DIMENSIONS for v in vectors):
            raise EmbedError(502, "embedder_bad_output", "The embedding service returned unexpected vectors.")
        self.model = str(body.get("model") or self.model)
        return [[float(x) for x in v] for v in vectors]
