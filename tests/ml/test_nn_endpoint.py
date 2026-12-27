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
from fastapi.testclient import TestClient

from backend.main import create_app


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
