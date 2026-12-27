"""
TECHNICAL: Test suite for SANValidator. Tests all validation,
           normalisation, and detection methods.
PLAIN ENGLISH: Tests that the chess move format checker works
               correctly for all types of valid and invalid moves.
Phase: 4 | Sprint: 4-1
"""
import pytest
import chess
from backend.chess_engine.san_validator import (
    SANValidator, SANValidationError
)

STARTING_FEN = chess.STARTING_FEN

@pytest.fixture
def validator():
    return SANValidator()

# ── Happy path ────────────────────────────────────────────────

def test_validate_pawn_move(validator):
    assert validator.validate("e4", STARTING_FEN) == True

def test_validate_knight_move(validator):
    assert validator.validate("Nf3", STARTING_FEN) == True

def test_validate_castling(validator):
    # Position where white can castle kingside
    fen = "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"
    assert validator.validate("O-O", fen) == True

def test_validate_capture_with_check(validator):
    fen = "r1bqkbnr/ppp2ppp/2np4/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 4"
    assert validator.validate("Bxf7+", fen) == True

def test_validate_game_full_game(validator):
    moves = ["e4", "e5", "Nf3", "Nc6", "Bb5"]
    result = validator.validate_game(moves)
    assert result == moves

# ── Edge cases ────────────────────────────────────────────────

def test_validate_en_passant(validator):
    # Set up en passant position
    board = chess.Board()
    for m in ["e4", "d5", "e5", "f5"]:
        board.push_san(m)
    assert validator.validate("exf6", board.fen()) == True

def test_validate_promotion(validator):
    fen = "8/P7/8/8/8/8/8/4K1k1 w - - 0 1"
    assert validator.validate("a8=Q", fen) == True

# ── Failure cases ─────────────────────────────────────────────

def test_reject_long_algebraic(validator):
    with pytest.raises(SANValidationError) as exc:
        validator.validate("e2e4", STARTING_FEN)
    assert "Long algebraic" in str(exc.value)

def test_reject_spoken_form(validator):
    with pytest.raises(SANValidationError) as exc:
        validator.validate("knight to f3", STARTING_FEN)
    assert "Spoken form" in str(exc.value)

def test_reject_illegal_move(validator):
    with pytest.raises(SANValidationError):
        validator.validate("e5", STARTING_FEN)  # pawn can't go 2 squares from e file starting position for black

def test_reject_nonexistent_square(validator):
    with pytest.raises(SANValidationError):
        validator.validate("Nz9", STARTING_FEN)

def test_validate_game_catches_illegal(validator):
    with pytest.raises(SANValidationError) as exc:
        validator.validate_game(["e4", "e5", "e5"])
    assert "index 2" in str(exc.value)

# ── Normalisation ─────────────────────────────────────────────

def test_normalize_long_algebraic_pawn(validator):
    result = validator.normalize("e2e4", STARTING_FEN)
    assert result == "e4"

def test_normalize_long_algebraic_knight(validator):
    result = validator.normalize("g1f3", STARTING_FEN)
    assert result == "Nf3"

def test_normalize_already_san(validator):
    result = validator.normalize("e4", STARTING_FEN)
    assert result == "e4"

def test_normalize_spoken_raises(validator):
    with pytest.raises(SANValidationError):
        validator.normalize("knight to f3", STARTING_FEN)

# ── Detection helpers ─────────────────────────────────────────

def test_is_long_algebraic_true(validator):
    assert validator.is_long_algebraic("e2e4") == True
    assert validator.is_long_algebraic("g1f3") == True
    assert validator.is_long_algebraic("e7e8q") == True

def test_is_long_algebraic_false(validator):
    assert validator.is_long_algebraic("e4") == False
    assert validator.is_long_algebraic("Nf3") == False
    assert validator.is_long_algebraic("O-O") == False

def test_is_spoken_form_true(validator):
    assert validator.is_spoken_form("knight to f3") == True
    assert validator.is_spoken_form("bishop takes d5") == True

def test_is_spoken_form_false(validator):
    assert validator.is_spoken_form("Nf3") == False
    assert validator.is_spoken_form("Bxd5") == False
