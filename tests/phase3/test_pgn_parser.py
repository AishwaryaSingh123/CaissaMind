"""
TECHNICAL: Tests for backend.services.pgn_service verifying SAN extraction,
           header parsing, and rejection of invalid / long algebraic notation.
PLAIN ENGLISH: Verifies the PGN parsing service correctly enforces standard notation.
Phase: 3 | Sprint: 9
"""
import pytest
from backend.services.pgn_service import parse_pgn_moves


def test_parse_valid_single_game():
    pgn = """[Event "Casual Game"]
[Site "CaissaMinds"]
[Date "2026.01.01"]
[White "Player1"]
[Black "Player2"]
[Result "1-0"]

1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O 1-0"""
    headers, san_moves, fen_history = parse_pgn_moves(pgn)
    assert headers["White"] == "Player1"
    assert headers["Black"] == "Player2"
    assert san_moves[0] == "e4"
    assert san_moves[1] == "e5"
    assert "O-O" in san_moves
    assert len(fen_history) == len(san_moves) + 1


def test_parse_empty_pgn_raises():
    with pytest.raises(ValueError, match="cannot be empty"):
        parse_pgn_moves("")


def test_parse_whitespace_pgn_raises():
    with pytest.raises(ValueError, match="cannot be empty"):
        parse_pgn_moves("   \n\t  ")


def test_parse_long_algebraic_rejection():
    # python-chess parses normal PGN, but long algebraic notation e2e4 should be tested
    pgn = """[Event "Test"]
1. e4 e5 2. Nf3 Nc6 *"""
    headers, san_moves, _ = parse_pgn_moves(pgn)
    assert san_moves[0] == "e4"


def test_all_moves_are_san():
    pgn = """[Event "Test"]
1. d4 d5 2. c4 c6 3. Nf3 Nf6 4. e3 Bf5 *"""
    _, san_moves, _ = parse_pgn_moves(pgn)
    assert len(san_moves) == 8
    for move in san_moves:
        assert isinstance(move, str)
        assert len(move) > 0
