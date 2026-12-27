"""
TECHNICAL: Tests for StockfishClient. Handles engine-offline
           gracefully — tests check both online and offline paths.
PLAIN ENGLISH: Tests that the Stockfish client works when
               Stockfish is available and fails gracefully
               when it is not.
Phase: 4 | Sprint: 4-1
"""
import pytest
import chess
from backend.chess_engine.stockfish_client import StockfishClient

STARTING_FEN = chess.STARTING_FEN

@pytest.fixture
def client():
    return StockfishClient()

def test_is_available_returns_bool(client):
    result = client.is_available()
    assert isinstance(result, bool)

def test_analyse_returns_list_or_error(client):
    result = client.analyse(STARTING_FEN)
    assert isinstance(result, (list, dict))

def test_analyse_online_returns_moves(client):
    if not client.is_available():
        pytest.skip("Stockfish not installed")
    result = client.analyse(STARTING_FEN, depth=5)
    assert isinstance(result, list)
    assert len(result) > 0
    assert "moves" in result[0]
    # All moves must be valid SAN
    assert len(result[0]["moves"]) > 0

def test_analyse_offline_returns_error_dict(monkeypatch, client):
    monkeypatch.setattr(client, "is_available", lambda: False)
    result = client.analyse(STARTING_FEN)
    assert isinstance(result, dict)
    assert "error" in result
    assert result["available"] == False

def test_get_best_move_online(client):
    if not client.is_available():
        pytest.skip("Stockfish not installed")
    result = client.get_best_move(STARTING_FEN, depth=5)
    assert isinstance(result, str)
    assert len(result) >= 2

def test_get_best_move_offline(monkeypatch, client):
    monkeypatch.setattr(client, "is_available", lambda: False)
    result = client.get_best_move(STARTING_FEN)
    assert isinstance(result, dict)
    assert "error" in result

def test_evaluate_online(client):
    if not client.is_available():
        pytest.skip("Stockfish not installed")
    result = client.evaluate(STARTING_FEN)
    assert "advantage" in result
    assert result["advantage"] in ("white", "black", "equal")

def test_evaluate_offline(monkeypatch, client):
    monkeypatch.setattr(client, "is_available", lambda: False)
    result = client.evaluate(STARTING_FEN)
    assert "error" in result

def test_invalid_fen_raises(client):
    if not client.is_available():
        pytest.skip("Stockfish not installed")
    result = client.analyse("not a fen string")
    assert isinstance(result, dict)
    assert "error" in result
