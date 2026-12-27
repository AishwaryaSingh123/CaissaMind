"""
TECHNICAL: Tests for OpeningDBClient. Uses monkeypatching to avoid
           real Lichess API calls and Redis dependency.
PLAIN ENGLISH: Tests opening lookups, cache hits, SAN move output,
               and graceful handling of API failures.
Phase: 4 | Sprint: 4-1
"""
import pytest
from unittest.mock import MagicMock
import chess
from backend.chess_engine.opening_db_client import OpeningDBClient
from backend.chess_engine.san_validator import SANValidator

STARTING_FEN = chess.STARTING_FEN


@pytest.fixture
def client():
    c = OpeningDBClient()
    c._redis = None
    return c


def test_query_returns_none_on_api_error(monkeypatch, client):
    import httpx

    def raise_error(*a, **k):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "get", raise_error)
    assert client.query(STARTING_FEN) is None


def test_query_mocked_response_structure(monkeypatch, client):
    import httpx

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "white": 400,
        "draws": 200,
        "black": 400,
        "opening": {"name": "King's Pawn Game", "eco": "B00"},
        "moves": [
            {"uci": "e2e4", "white": 300, "draws": 100, "black": 200},
            {"uci": "d2d4", "white": 100, "draws": 100, "black": 200},
        ]
    }
    mock_response.raise_for_status = MagicMock()
    monkeypatch.setattr(httpx, "get", lambda *a, **k: mock_response)

    result = client.query(STARTING_FEN)
    assert result is not None
    assert result["opening_name"] == "King's Pawn Game"
    assert result["eco_code"] == "B00"
    assert result["total_games"] == 1000
    assert isinstance(result["top_moves"], list)
    assert result["top_moves"][0]["move"] == "e4"


def test_cache_hit_skips_api(monkeypatch, client):
    cached_data = {
        "opening_name": "Sicilian Defence",
        "eco_code": "B20",
        "total_games": 10,
        "white_wins": 4,
        "draws": 2,
        "black_wins": 4,
        "top_moves": [{"move": "c5", "games": 10}]
    }
    monkeypatch.setattr(client, "_cache_get", lambda fen: cached_data)

    api_called = []
    import httpx
    monkeypatch.setattr(
        httpx, "get",
        lambda *a, **k: api_called.append(True)
    )

    result = client.query(STARTING_FEN)
    assert result == cached_data
    assert len(api_called) == 0


def test_get_opening_name_format(monkeypatch, client):
    monkeypatch.setattr(
        client,
        "query",
        lambda fen: {
            "opening_name": "Ruy Lopez",
            "eco_code": "C60",
            "total_games": 1,
            "top_moves": [],
        }
    )
    name = client.get_opening_name(STARTING_FEN)
    assert name == "Ruy Lopez (C60)"


def test_all_moves_are_san_format(monkeypatch, client):
    import httpx

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "white": 100,
        "draws": 0,
        "black": 0,
        "opening": {"name": "Starting Position", "eco": "A00"},
        "moves": [
            {"uci": "e2e4", "white": 50, "draws": 0, "black": 0},
            {"uci": "g1f3", "white": 50, "draws": 0, "black": 0},
        ]
    }
    mock_response.raise_for_status = MagicMock()
    monkeypatch.setattr(httpx, "get", lambda *a, **k: mock_response)

    result = client.query(STARTING_FEN)
    validator = SANValidator()
    for entry in result["top_moves"]:
        assert validator.validate(entry["move"], STARTING_FEN) is True
        assert " " not in entry["move"]
