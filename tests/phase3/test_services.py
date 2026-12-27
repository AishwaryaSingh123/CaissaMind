"""
TECHNICAL: Tests for backend.services.blind_spot_service, archetype_service,
           and puzzle_service.
PLAIN ENGLISH: Tests weakness profiling, player styles, and tactical puzzles.
Phase: 3 | Sprint: 9
"""
import pytest
from backend.models.user import User
from backend.services.blind_spot_service import detect_blind_spots, list_blind_spots
from backend.services.archetype_service import classify_archetype, assign_archetype
from backend.services.puzzle_service import create_puzzle, check_solution, get_puzzle


def test_classify_archetype_most_frequent():
    signals = ["Attacker", "Tactical", "Attacker", "Positional"]
    assert classify_archetype(signals) == "Attacker"


def test_classify_archetype_fallback_universal():
    assert classify_archetype([]) == "Universal"
    assert classify_archetype(["UnknownStyle", "AnotherInvalid"]) == "Universal"


def test_assign_archetype_persists(db_session):
    user = User(username="tactician", email="tactician@example.com", hashed_password="pw")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    assigned = assign_archetype(db_session, user.id, ["Tactical", "Tactical"])
    assert assigned == "Tactical"
    assert user.archetype == "Tactical"


def test_detect_and_list_blind_spots(db_session):
    user = User(username="blunderer", email="blunderer@example.com", hashed_password="pw")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    events = [
        {"pattern_id": "time_pressure_blunder", "title": "Time Blunder", "description": "Blundered under 30s"},
        {"pattern_id": "time_pressure_blunder", "title": "Time Blunder", "description": "Blundered under 30s"},
        {"pattern_id": "back_rank_weakness", "title": "Back Rank", "description": "Back rank mate weakness"}
    ]

    records = detect_blind_spots(db_session, user.id, events)
    assert len(records) == 2
    assert records[0].pattern_id == "time_pressure_blunder"

    listed = list_blind_spots(db_session, user.id)
    assert len(listed) == 2


def test_create_and_check_puzzle_solution(db_session):
    fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"
    solution = ["e5", "Nf3"]

    puzzle = create_puzzle(db_session, user_id=None, fen=fen, solution_san=solution)
    assert puzzle.id is not None

    # Correct solution move
    assert check_solution(puzzle, "e5") is True

    # Wrong solution move
    assert check_solution(puzzle, "c5") is False

    # Check retrieval
    fetched = get_puzzle(db_session, puzzle.id)
    assert fetched is not None
    assert fetched.fen == fen
