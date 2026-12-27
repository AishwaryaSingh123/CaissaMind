"""
TECHNICAL: Tests for MaiaClient. Uses monkeypatching to avoid
           real network calls. Tests both online and offline paths.
PLAIN ENGLISH: Tests that the Maia client works correctly and
               handles network failures gracefully.
Phase: 4 | Sprint: 4-1
"""
import pytest
from unittest.mock import patch, MagicMock
from backend.chess_engine.maia_client import MaiaClient
import chess

STARTING_FEN = chess.STARTING_FEN


@pytest.fixture
def client():
    return MaiaClient()


# ── is_available ──────────────────────────────────────────────

def test_is_available_returns_bool(client):
    """
    TECHNICAL: Confirms is_available returns bool not exception.
    PLAIN ENGLISH: Checks the availability check gives a yes/no.
    """
    result = client.is_available()
    assert isinstance(result, bool)


def test_is_available_offline(monkeypatch, client):
    """
    TECHNICAL: Monkeypatches httpx to simulate network failure.
    PLAIN ENGLISH: Simulates no internet and checks graceful handling.
    """
    import httpx

    def raise_error(*args, **kwargs):
        raise httpx.ConnectError("No network")

    monkeypatch.setattr(httpx, "get", raise_error)
    assert client.is_available() == False


# ── predict_move ──────────────────────────────────────────────

def test_predict_move_offline_returns_error(monkeypatch, client):
    """
    TECHNICAL: Ensures predict_move returns error dict not exception
               when Lichess is unreachable.
    PLAIN ENGLISH: Checks that a network failure gives an error
                   message not a crash.
    """
    monkeypatch.setattr(client, "is_available", lambda: False)
    result = client.predict_move(STARTING_FEN)
    assert isinstance(result, dict)
    assert "error" in result
    assert result["available"] == False


def test_predict_move_online_mock(monkeypatch, client):
    """
    TECHNICAL: Mocks Lichess API response to test parsing logic
               without a real network call.
    PLAIN ENGLISH: Simulates Lichess returning moves and checks
                   that we extract the right one.
    """
    import httpx

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "moves": [
            {"uci": "e2e4", "white": 1000, "draws": 200, "black": 800},
            {"uci": "d2d4", "white": 800, "draws": 300, "black": 700},
        ]
    }
    mock_response.raise_for_status = MagicMock()

    monkeypatch.setattr(client, "is_available", lambda: True)
    monkeypatch.setattr(httpx, "get", lambda *a, **k: mock_response)

    result = client.predict_move(STARTING_FEN, elo=1500)
    assert isinstance(result, str)
    assert result == "e4"


# ── get_human_probability ─────────────────────────────────────

def test_human_probability_returns_float(monkeypatch, client):
    """
    TECHNICAL: Checks probability calculation from mocked Lichess data.
    PLAIN ENGLISH: Verifies the likelihood score is a valid number.
    """
    import httpx

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "moves": [
            {"uci": "e2e4", "white": 600, "draws": 200, "black": 200},
            {"uci": "d2d4", "white": 0, "draws": 0, "black": 0},
        ]
    }
    mock_response.raise_for_status = MagicMock()
    monkeypatch.setattr(httpx, "get", lambda *a, **k: mock_response)

    prob = client.get_human_probability(STARTING_FEN, "e4")
    assert isinstance(prob, float)
    assert 0.0 <= prob <= 1.0
    assert prob == 1.0  # e4 has all the games


def test_human_probability_unknown_move(monkeypatch, client):
    """
    TECHNICAL: Move not in database returns 0.0 probability.
    PLAIN ENGLISH: A move nobody plays gets a zero score.
    """
    import httpx

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "moves": [
            {"uci": "e2e4", "white": 1000, "draws": 200, "black": 800},
        ]
    }
    mock_response.raise_for_status = MagicMock()
    monkeypatch.setattr(httpx, "get", lambda *a, **k: mock_response)

    prob = client.get_human_probability(STARTING_FEN, "Nf3")
    assert prob == 0.0


def test_human_probability_network_error(monkeypatch, client):
    """
    TECHNICAL: Network error returns 0.0 not exception.
    PLAIN ENGLISH: If Lichess is unreachable the score is 0.
    """
    import httpx
    monkeypatch.setattr(
        httpx, "get",
        lambda *a, **k: (_ for _ in ()).throw(
            httpx.ConnectError("offline")
        )
    )
    prob = client.get_human_probability(STARTING_FEN, "e4")
    assert prob == 0.0


# ── _elo_to_rating_bracket ────────────────────────────────────

def test_elo_brackets(client):
    """
    TECHNICAL: Verifies ELO bracket mapping returns strings.
    PLAIN ENGLISH: Checks that skill levels map to the right
                   Lichess rating ranges.
    """
    assert isinstance(client._elo_to_rating_bracket(800), str)
    assert isinstance(client._elo_to_rating_bracket(1200), str)
    assert isinstance(client._elo_to_rating_bracket(1600), str)
    assert isinstance(client._elo_to_rating_bracket(2000), str)
    assert isinstance(client._elo_to_rating_bracket(2500), str)
