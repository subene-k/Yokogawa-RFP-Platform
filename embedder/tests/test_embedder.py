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
