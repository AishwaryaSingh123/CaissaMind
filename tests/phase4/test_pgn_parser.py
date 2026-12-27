"""
TECHNICAL: Tests for PGNParser including seed dataset validation.
           The seed dataset test is the critical Phase 4 test —
           it proves the parser handles real-world PGN correctly.
PLAIN ENGLISH: Tests the PGN parser on individual games and on
               the full seed dataset of 1,000+ games.
Phase: 4 | Sprint: 4-1
"""
import os
import pytest
import chess
from backend.chess_engine.pgn_parser import PGNParser, PGNParseError

SEED_PGN_PATH = os.path.join(
    os.path.dirname(__file__),
    "../../data/pgn_seed/seed_games.pgn"
)

SAMPLE_PGN = """
[Event "Test Game"]
[White "Player A"]
[Black "Player B"]
[Result "1-0"]

1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 1-0
"""

MULTI_PGN = """
[Event "Game 1"]
[Result "1-0"]
1. e4 e5 2. Nf3 Nc6 1-0

[Event "Game 2"]
[Result "0-1"]
1. d4 d5 2. c4 dxc4 0-1
"""

INVALID_PGN = """
[Event "Bad Game"]
[Result "*"]
1. e5 e5 2. Nf3 Nc6 *
"""


@pytest.fixture
def parser():
    return PGNParser()


# ── Happy path ────────────────────────────────────────────────

def test_parse_single_game(parser):
    games = parser.parse(SAMPLE_PGN)
    assert len(games) == 1
    g = games[0]
    assert g["white"] == "Player A"
    assert g["black"] == "Player B"
    assert g["result"] == "1-0"
    assert len(g["moves"]) == 10
    assert g["moves"][0] == "e4"
    assert g["moves"][1] == "e5"


def test_parse_multi_game(parser):
    games = parser.parse(MULTI_PGN)
    assert len(games) == 2
    assert games[0]["result"] == "1-0"
    assert games[1]["result"] == "0-1"


def test_all_moves_are_san(parser):
    games = parser.parse(SAMPLE_PGN)
    board = chess.Board()
    for move_san in games[0]["moves"]:
        assert isinstance(move_san, str)
        assert len(move_san) >= 2
        board.push_san(move_san)


def test_extract_positions(parser):
    games = parser.parse(SAMPLE_PGN)
    positions = parser.extract_positions(games[0])
    assert len(positions) == len(games[0]["moves"])
    for fen in positions:
        assert isinstance(fen, str)
        assert len(fen.split(" ")) == 6


# ── Edge cases ────────────────────────────────────────────────

def test_parse_empty_string(parser):
    games = parser.parse("")
    assert games == []


def test_parse_skips_illegal_moves(parser):
    games = parser.parse(INVALID_PGN)
    # e5 is illegal on move 1 for white — game should be skipped
    assert len(games) == 0


def test_parse_file_not_found(parser):
    with pytest.raises(PGNParseError):
        parser.parse_file("/nonexistent/path/games.pgn")


def test_extract_positions_empty_game(parser):
    positions = parser.extract_positions({"moves": []})
    assert positions == []


# ── Seed dataset test (most important test in Phase 4) ────────

@pytest.mark.skipif(
    not os.path.exists(SEED_PGN_PATH),
    reason="Seed dataset not found at data/pgn_seed/seed_games.pgn"
)
def test_seed_dataset_parses_without_crash(parser):
    """
    TECHNICAL: Parses entire seed dataset. Accepts that some games
               may be skipped (logged as warnings) but verifies
               at least 900 of 1,000+ games parse successfully.
    PLAIN ENGLISH: Tests the parser on the full dataset of 1,000+
                   real chess games. At least 90% must parse correctly.
    """
    games = parser.parse_file(SEED_PGN_PATH)
    assert len(games) >= 900, (
        f"Only {len(games)} games parsed from seed dataset. "
        f"Expected at least 900. Check ERROR_LOG.md for skipped games."
    )
    # All returned games must have moves
    for g in games:
        assert len(g["moves"]) > 0
        assert g["result"] in ("1-0", "0-1", "1/2-1/2", "*")
    print(f"\nSeed dataset: {len(games)} games parsed successfully")
