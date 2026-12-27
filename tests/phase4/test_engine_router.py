"""
TECHNICAL: Integration tests for EngineRouter. Uses monkeypatching
           to simulate all engine online/offline states.
PLAIN ENGLISH: Tests that the engine router correctly directs
               requests and handles failures gracefully.
Phase: 4 | Sprint: 4-1
"""
import pytest
import chess
from unittest.mock import MagicMock
from backend.chess_engine.engine_router import EngineRouter

STARTING_FEN = chess.STARTING_FEN
KQK_FEN = "8/8/8/8/8/8/6K1/3k1Q2 w - - 0 1"


@pytest.fixture
def router():
    return EngineRouter()


def test_get_engine_status_returns_dict(router):
    status = router.get_engine_status()
    assert isinstance(status, dict)
    assert set(status.keys()) == {
        "stockfish", "maia", "lczero",
        "tablebase", "opening_db"
    }
    for v in status.values():
        assert isinstance(v, bool)


def test_analyse_position_returns_dict(monkeypatch, router):
    monkeypatch.setattr(
        router.stockfish, "analyse",
        lambda *a, **k: [{"moves": ["e4"], "score_cp": 30}]
    )
    monkeypatch.setattr(
        router.stockfish, "evaluate",
        lambda *a, **k: {"score_cp": 30, "advantage": "equal", "available": True}
    )
    monkeypatch.setattr(router.tablebase, "should_activate", lambda fen: False)
    monkeypatch.setattr(router.opening_db, "query", lambda fen: None)
    result = router.analyse_position(STARTING_FEN)
    assert isinstance(result, dict)
    assert "engine_lines" in result
    assert "tablebase" in result
    assert "opening" in result
    assert "evaluation" in result


def test_analyse_position_tablebase_activates_for_endgame(
    monkeypatch, router
):
    monkeypatch.setattr(
        router.stockfish, "analyse",
        lambda *a, **k: []
    )
    monkeypatch.setattr(
        router.stockfish, "evaluate",
        lambda *a, **k: {"error": "offline"}
    )
    monkeypatch.setattr(router.opening_db, "query", lambda fen: None)
    mock_tb = MagicMock()
    mock_tb.should_activate.return_value = True
    mock_tb.query.return_value = {"result": "win", "dtm": 10}
    monkeypatch.setattr(router, "tablebase", mock_tb)

    result = router.analyse_position(KQK_FEN)
    mock_tb.query.assert_called_once()
    assert result["tablebase"] is not None


def test_analyse_position_no_tablebase_for_starting(
    monkeypatch, router
):
    monkeypatch.setattr(
        router.stockfish, "analyse",
        lambda *a, **k: []
    )
    monkeypatch.setattr(
        router.stockfish, "evaluate",
        lambda *a, **k: {"error": "offline"}
    )
    monkeypatch.setattr(router.opening_db, "query", lambda fen: None)
    mock_tb = MagicMock()
    mock_tb.should_activate.return_value = False
    monkeypatch.setattr(router, "tablebase", mock_tb)

    result = router.analyse_position(STARTING_FEN)
    mock_tb.query.assert_not_called()
    assert result["tablebase"] is None


def test_get_human_move_falls_back_when_maia_offline(
    monkeypatch, router
):
    monkeypatch.setattr(
        router.maia, "predict_move",
        lambda *a, **k: {"error": "offline", "available": False}
    )
    monkeypatch.setattr(
        router.stockfish, "get_best_move",
        lambda *a, **k: "e4"
    )
    result = router.get_human_move(STARTING_FEN)
    assert result == "e4"


def test_get_sparring_move_returns_string_or_error(
    monkeypatch, router
):
    monkeypatch.setattr(
        router.lczero, "get_move",
        lambda *a, **k: "Nf3"
    )
    result = router.get_sparring_move(STARTING_FEN, elo_target=1200)
    assert result == "Nf3"


def test_consensus_move_returns_string(monkeypatch, router):
    monkeypatch.setattr(
        router.stockfish, "analyse",
        lambda *a, **k: [
            {"moves": ["e4"], "score_cp": 50},
            {"moves": ["d4"], "score_cp": 30},
        ]
    )
    monkeypatch.setattr(
        router.maia, "get_human_probability",
        lambda *a, **k: 0.4
    )
    result = router.get_consensus_move(
        fen=STARTING_FEN,
        champion_archetype="attacker",
        rag_suggestions=["e4", "e4", "Nf3"]
    )
    assert isinstance(result, str)
    assert result in ["e4", "d4"]


def test_consensus_falls_back_when_stockfish_offline(
    monkeypatch, router
):
    monkeypatch.setattr(
        router.stockfish, "analyse",
        lambda *a, **k: {"error": "offline", "available": False}
    )
    result = router.get_consensus_move(
        fen=STARTING_FEN,
        champion_archetype="attacker",
        rag_suggestions=["e4"]
    )
    assert result == "e4"


def test_no_direct_client_imports_in_routers():
    """
    TECHNICAL: Verifies that backend/routers/ does not import
               individual engine clients directly — only EngineRouter.
    PLAIN ENGLISH: Checks that the rest of the app only talks to
                   the router, not directly to individual engines.
    """
    import os
    import re

    routers_dir = os.path.join(
        os.path.dirname(__file__),
        "../../backend/routers"
    )

    bad_imports = []
    pattern = re.compile(
        r"from backend\.chess_engine\."
        r"(?!__init__)[a-z_]+\s+import"
    )

    for fname in os.listdir(routers_dir):
        if not fname.endswith(".py"):
            continue
        fpath = os.path.join(routers_dir, fname)
        with open(fpath) as f:
            for i, line in enumerate(f, 1):
                if pattern.search(line):
                    bad_imports.append(f"{fname}:{i}: {line.strip()}")

    assert bad_imports == [], (
        "Routers importing engine clients directly:\n"
        + "\n".join(bad_imports)
    )
