"""Tests for GET /analysis/nn experimental endpoint."""

from __future__ import annotations

import os
from unittest.mock import patch

os.environ.setdefault("JWT_SECRET", "test-only-fake-jwt-secret-ml")
os.environ.setdefault("ADMIN_USERNAME", "test-admin")
os.environ.setdefault("ADMIN_PASSWORD", "test-only-fake-admin-password")
os.environ.setdefault("ADMIN_JWT_SECRET", "test-only-fake-admin-jwt-secret")
os.environ.setdefault("SKIP_MONGO_STARTUP", "true")

import chess
import pytest
from fastapi.testclient import TestClient

from backend.database import redis_client
from backend.main import create_app


@pytest.fixture(autouse=True)
def _reset_nn_cache(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    redis_client.reset_redis_client_for_tests(None)
    yield
    redis_client.reset_redis_client_for_tests(None)


def _client() -> TestClient:
    return TestClient(create_app())


def test_nn_endpoint_returns_503_when_disabled(monkeypatch) -> None:
    monkeypatch.setenv("NN_EVAL_ENABLED", "false")
    res = _client().get("/analysis/nn", params={"fen": chess.STARTING_FEN})
    assert res.status_code == 503


def test_nn_endpoint_returns_503_when_model_missing(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("NN_EVAL_ENABLED", "true")
    monkeypatch.setenv("NN_MODEL_PATH", str(tmp_path / "missing.onnx"))
    res = _client().get("/analysis/nn", params={"fen": chess.STARTING_FEN})
    assert res.status_code == 503


def test_nn_endpoint_returns_422_on_invalid_fen(monkeypatch) -> None:
    monkeypatch.setenv("NN_EVAL_ENABLED", "true")
    res = _client().get("/analysis/nn", params={"fen": "not-a-fen"})
    assert res.status_code == 422


def test_nn_endpoint_returns_200_with_contract_payload(monkeypatch) -> None:
    monkeypatch.setenv("NN_EVAL_ENABLED", "true")
    payload = {
        "fen": chess.STARTING_FEN,
        "score_norm": 0.05,
        "score_cp_approx": 20,
        "side_to_move": "white",
        "model_version": "v1",
        "experimental": True,
    }
    with patch("ml.runtime.evaluate_fen", return_value=payload):
        res = _client().get("/analysis/nn", params={"fen": chess.STARTING_FEN})
    assert res.status_code == 200
    assert res.json() == payload


def test_nn_endpoint_returns_422_on_oversized_fen(monkeypatch) -> None:
    monkeypatch.setenv("NN_EVAL_ENABLED", "true")
    res = _client().get("/analysis/nn", params={"fen": "a" * 500})
    assert res.status_code == 422


def test_nn_endpoint_returns_503_on_corrupt_onnx_file(monkeypatch, tmp_path) -> None:
    """Contract (part-b.md s1): unreadable/corrupt model must return 503, never 500."""
    corrupt = tmp_path / "corrupt.onnx"
    corrupt.write_bytes(b"not-a-valid-onnx-protobuf")
    monkeypatch.setenv("NN_EVAL_ENABLED", "true")
    monkeypatch.setenv("NN_MODEL_PATH", str(corrupt))
    client = TestClient(create_app(), raise_server_exceptions=False)
    res = client.get("/analysis/nn", params={"fen": chess.STARTING_FEN})
    assert res.status_code == 503
