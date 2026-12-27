"""
TECHNICAL: Tests for LCZeroClient. Monkeypatches engine subprocess
           to avoid requiring lc0 binary in CI environment.
PLAIN ENGLISH: Tests the LCZero client including offline fallback.
Phase: 4 | Sprint: 4-1
"""
import pytest
from unittest.mock import patch, MagicMock
import chess
from backend.chess_engine.lczero_client import (
    LCZeroClient, ELO_NODE_MAP
)

STARTING_FEN = chess.STARTING_FEN


@pytest.fixture
def client():
    return LCZeroClient()


def test_is_available_returns_bool(client):
    assert isinstance(client.is_available(), bool)


def test_set_skill_level_low_elo(client):
    client.set_skill_level(800)
    assert client._current_nodes == ELO_NODE_MAP[0][1]


def test_set_skill_level_high_elo(client):
    client.set_skill_level(2200)
    assert client._current_nodes >= 3200


def test_set_skill_level_mid_elo(client):
    client.set_skill_level(1500)
    assert 200 <= client._current_nodes <= 1600


def test_get_move_offline_uses_fallback(monkeypatch, client):
    monkeypatch.setattr(client, "is_available", lambda: False)
    monkeypatch.setattr(
        client, "_stockfish_fallback",
        lambda fen, nodes: "e4"
    )
    result = client.get_move(STARTING_FEN)
    assert result == "e4"


def test_get_move_returns_string_or_error(monkeypatch, client):
    monkeypatch.setattr(client, "is_available", lambda: False)
    result = client.get_move(STARTING_FEN)
    assert isinstance(result, (str, dict))


def test_get_move_with_policy_structure(monkeypatch, client):
    monkeypatch.setattr(client, "get_move", lambda *a, **k: "e4")
    result = client.get_move_with_policy(STARTING_FEN)
    assert isinstance(result, dict)
    assert "best_move" in result
    assert "policy" in result
    assert result["best_move"] == "e4"


def test_elo_node_map_ordered():
    elos = [e for e, _ in ELO_NODE_MAP]
    nodes = [n for _, n in ELO_NODE_MAP]
    assert elos == sorted(elos)
    assert nodes == sorted(nodes)
