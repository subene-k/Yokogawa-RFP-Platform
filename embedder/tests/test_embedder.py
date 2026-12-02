from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from yrfp_embedder.app import create_app

TOKEN = "e" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def fake_loader():  # type: ignore[no-untyped-def]
    return lambda texts: [[1.0] + [0.0] * 1023 for _ in texts]


def _ready(client: TestClient) -> None:
    for _ in range(100):
        if client.get("/health").json()["loaded"]:
            return
        time.sleep(0.01)
    raise AssertionError("model did not load")


def test_embed_returns_1024_dimensional_vectors() -> None:
    client = TestClient(create_app(loader=fake_loader, token=TOKEN))
    _ready(client)
    r = client.post("/embed", json={"texts": ["a", "b"]}, headers=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body["model"] == "bge-m3" and body["dimensions"] == 1024 and len(body["vectors"]) == 2


def test_auth_limits_and_loading_state() -> None:
    def slow():  # type: ignore[no-untyped-def]
        time.sleep(0.5)
        return fake_loader()

    client = TestClient(create_app(loader=slow, token=TOKEN))
    assert client.post("/embed", json={"texts": ["a"]}).status_code == 401
    assert client.post("/embed", json={"texts": ["a"]}, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.post("/embed", json={"texts": ["a"]}, headers=AUTH).status_code == 503  # still loading
    assert client.post("/embed", json={"texts": []}, headers=AUTH).status_code == 422
    assert client.post("/embed", json={"texts": ["x"] * 65}, headers=AUTH).status_code == 422
    assert client.post("/embed", json={"texts": ["x" * 8001]}, headers=AUTH).status_code == 422


def test_failed_model_load_is_reported() -> None:
    def broken():  # type: ignore[no-untyped-def]
        raise OSError("no network")

    client = TestClient(create_app(loader=broken, token=TOKEN))
    time.sleep(0.05)
    assert client.get("/health").json()["error"] == "OSError"
    assert client.post("/embed", json={"texts": ["a"]}, headers=AUTH).status_code == 503


def test_short_token_refused() -> None:
    with pytest.raises(RuntimeError):
        create_app(loader=fake_loader, token="short")


def test_one_encode_at_a_time_sub_batches_and_queries_first() -> None:
    """Memory stays bounded (never two encodes at once), documents go in small sub-batches, and a query that arrives
    while documents are queued is served before the remaining document sub-batches."""
    import threading

    from yrfp_embedder.app import EncodeScheduler

    log: list[tuple[str, int]] = []
    active = 0
    peak = 0
    lock = threading.Lock()
    doc_started = threading.Event()

    def encoder(texts: list[str]) -> list[list[float]]:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
            log.append((texts[0][0], len(texts)))
        if texts[0].startswith("d"):
            doc_started.set()
            time.sleep(0.05)
        with lock:
            active -= 1
        return [[0.0] * 1024 for _ in texts]

    sched = EncodeScheduler(sub_batch=2)
    docs = threading.Thread(target=lambda: sched.encode(encoder, [f"d{i}" for i in range(6)], "document"))
    docs.start()
    doc_started.wait(1)
    sched.encode(encoder, ["q1"], "query")
    docs.join(2)
    assert peak == 1
    assert [n for kind, n in log if kind == "d"] == [2, 2, 2]
    assert log.index(("q", 1)) < 3  # the query ran before the last document sub-batch
