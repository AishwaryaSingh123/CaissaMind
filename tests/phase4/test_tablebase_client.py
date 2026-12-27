"""
TECHNICAL: Tests for TablebaseClient. Uses monkeypatching to avoid
           real Lichess API calls and Redis dependency.
PLAIN ENGLISH: Tests the tablebase client works correctly and
               handles API failures and piece count gating.
Phase: 4 | Sprint: 4-1
"""
import pytest
from unittest.mock import patch, MagicMock
import chess
from backend.chess_engine.tablebase_client import TablebaseClient

# KQK — White king + queen vs black king (3 pieces, tablebase applies)
KQK_FEN = "8/8/8/8/8/8/6K1/3k1Q2 w - - 0 1"
# Starting position (32 pieces — tablebase should NOT activate)
STARTING_FEN = chess.STARTING_FEN
# 8 pieces — just above tablebase threshold
EIGHT_PIECE_FEN = "8/8/8/8/1r6/8/PPPPPPPP/4K3 w - - 0 1"


@pytest.fixture
def client():
    c = TablebaseClient()
    c._redis = None  # disable Redis for tests
    return c


def test_piece_count_starting(client):
    assert client.piece_count(STARTING_FEN) == 32


def test_piece_count_kqk(client):
    assert client.piece_count(KQK_FEN) == 3


def test_piece_count_endgame(client):
    fen = "8/8/8/8/8/8/5PP1/4K3 w - - 0 1"
    assert client.piece_count(fen) == 3


def test_should_activate_kqk(client):
    assert client.should_activate(KQK_FEN) == True


def test_should_activate_starting(client):
    assert client.should_activate(STARTING_FEN) == False


def test_should_activate_eight_pieces(client):
    assert client.should_activate(EIGHT_PIECE_FEN) == False


def test_query_returns_none_for_starting(client):
    result = client.query(STARTING_FEN)
    assert result is None


def test_query_returns_none_for_eight_pieces(client):
    result = client.query(EIGHT_PIECE_FEN)
    assert result is None


def test_query_mocked_api_response(monkeypatch, client):
    import httpx
    from unittest.mock import MagicMock

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "category": "win",
        "dtm": 15,
        "dtz": 5,
        "moves": [{"uci": "f1d3", "dtz": 5}]
    }
    mock_response.raise_for_status = MagicMock()
    monkeypatch.setattr(httpx, "get", lambda *a, **k: mock_response)

    result = client.query(KQK_FEN)
    assert result is not None
    assert result["result"] == "win"
    assert result["dtm"] == 15
    assert "best_move" in result
    assert result["piece_count"] == 3


def test_query_handles_api_error(monkeypatch, client):
    import httpx

    def raise_error(*a, **k):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "get", raise_error)
    result = client.query(KQK_FEN)
    assert result is None


def test_cache_hit_skips_api(monkeypatch, client):
    cached_data = {
        "result": "win", "dtm": 10, "dtz": 3,
        "best_move": "Qd3", "best_move_uci": "f1d3",
        "category": "win", "piece_count": 3
    }
    monkeypatch.setattr(client, "_cache_get", lambda fen: cached_data)

    api_called = []
    import httpx
    monkeypatch.setattr(
        httpx, "get",
        lambda *a, **k: api_called.append(True)
    )

    result = client.query(KQK_FEN)
    assert result == cached_data
    assert len(api_called) == 0
