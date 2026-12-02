"""Self-hosted embedding service (Phase 5, decision D-048).

Runs BAAI/bge-m3 (MIT licence; multilingual; 1024-dimensional dense vectors) with sentence-transformers on CPU.
Reachable only on the internal network and only by the AI Gateway (bearer service token, constant-time compare).
No text is logged. The model is downloaded once into the ``/models`` volume on first start; until it is loaded the
service answers 503 so callers can retry.

One encode runs at a time (memory stays bounded; parallel encodes of long passages ran the container out of
memory), document batches are split into small sub-batches, and search queries go ahead of waiting document work,
so a search answers in about a second even while a bulk library load is being indexed.

Run with: uvicorn --factory yrfp_embedder.app:create_app --port 8200
"""

from __future__ import annotations

import hmac
import os
import threading
import time
from collections.abc import Callable
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

DIMENSIONS = 1024
MAX_TEXTS = 64
MAX_CHARS = 8_000


class EmbedIn(BaseModel):
    texts: list[Annotated[str, Field(max_length=MAX_CHARS)]] = Field(min_length=1, max_length=MAX_TEXTS)
    purpose: Literal["document", "query"] = "document"


class EmbedOut(BaseModel):
    model: str
    dimensions: int
    vectors: list[list[float]]


Encoder = Callable[[list[str]], list[list[float]]]


def load_bge_m3(model_name: str, cache_dir: str) -> Encoder:
    """Load bge-m3 with sentence-transformers (imported lazily: tests use a fake encoder and need no torch)."""
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(model_name, device="cpu", cache_folder=cache_dir)

    def encode(texts: list[str]) -> list[list[float]]:
        vectors: Any = model.encode(texts, batch_size=len(texts), normalize_embeddings=True, convert_to_numpy=True)
        return [[float(x) for x in v] for v in vectors]

    return encode


class EncodeScheduler:
    """Runs one encode at a time; queries are served before waiting document sub-batches."""

    def __init__(self, sub_batch: int) -> None:
        self.sub_batch = max(1, sub_batch)
        self._cond = threading.Condition()
        self._busy = False
        self._queries_waiting = 0

    def _run(self, encoder: Encoder, texts: list[str], query: bool) -> list[list[float]]:
        with self._cond:
            if query:
                self._queries_waiting += 1
            try:
                while self._busy or (not query and self._queries_waiting):
                    self._cond.wait()
                self._busy = True
            finally:
                if query:
                    self._queries_waiting -= 1
        try:
            return encoder(texts)
        finally:
            with self._cond:
                self._busy = False
                self._cond.notify_all()

    def encode(self, encoder: Encoder, texts: list[str], purpose: str) -> list[list[float]]:
        if purpose == "query":
            return self._run(encoder, texts, query=True)
        out: list[list[float]] = []
        for i in range(0, len(texts), self.sub_batch):
            out.extend(self._run(encoder, texts[i : i + self.sub_batch], query=False))
        return out


class ModelHolder:
    """Loads the model in the background so the container becomes reachable (and healthy) quickly."""

    def __init__(self, loader: Callable[[], Encoder]) -> None:
        self.loader = loader
        self.encoder: Encoder | None = None
        self.error: str | None = None
        self.loaded_at: float | None = None

    def start(self) -> None:
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self) -> None:
        try:
            self.encoder = self.loader()
            self.loaded_at = time.time()
        except Exception as exc:  # noqa: BLE001 - reported on /health, never crashes the service
            self.error = type(exc).__name__


def create_app(loader: Callable[[], Encoder] | None = None, token: str | None = None) -> FastAPI:
    model_name = os.environ.get("YRFP_EMBED_MODEL", "BAAI/bge-m3")
    cache_dir = os.environ.get("YRFP_EMBED_CACHE", "/models")
    expected = token if token is not None else os.environ.get("YRFP_EMBED_TOKEN", "")
    if len(expected) < 32:
        raise RuntimeError("YRFP_EMBED_TOKEN must be at least 32 characters")
    holder = ModelHolder(loader or (lambda: load_bge_m3(model_name, cache_dir)))
    scheduler = EncodeScheduler(int(os.environ.get("YRFP_EMBED_SUB_BATCH", "1")))
    holder.start()
    app = FastAPI(title="YRFP Embedder", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)

    def auth(authorization: Annotated[str | None, Header()] = None) -> None:
        supplied = (authorization or "").removeprefix("Bearer ").strip()
        if not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
            raise HTTPException(401, "Valid service token required.")

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "model": model_name, "loaded": holder.encoder is not None, "error": holder.error}

    @app.post("/embed", response_model=EmbedOut, dependencies=[Depends(auth)])
    def embed(body: EmbedIn) -> EmbedOut:
        if holder.encoder is None:
            raise HTTPException(503, "The embedding model is still loading." if not holder.error else "Model failed.")
        vectors = scheduler.encode(holder.encoder, body.texts, body.purpose)
        if any(len(v) != DIMENSIONS for v in vectors):
            raise HTTPException(500, "Unexpected embedding dimension.")
        return EmbedOut(model=model_name.split("/")[-1], dimensions=DIMENSIONS, vectors=vectors)

    return app
