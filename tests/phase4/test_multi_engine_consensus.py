"""
TECHNICAL: Tests for compute_consensus weighted voting function.
PLAIN ENGLISH: Tests that the move selection system correctly
               picks moves based on different playing styles.
Phase: 4 | Sprint: 4-1
"""
import pytest
from backend.chess_engine.multi_engine_consensus import (
    compute_consensus, get_archetype_weights,
    _normalise_scores, _rag_vote_score,
    DEFAULT_WEIGHTS, ARCHETYPE_WEIGHTS
)


# ── _normalise_scores ─────────────────────────────────────────

def test_normalise_scores_sums_to_one():
    result = _normalise_scores([100, 200, 300])
    assert abs(sum(result) - 1.0) < 0.001


def test_normalise_scores_all_zero():
    result = _normalise_scores([0, 0, 0])
    assert all(abs(r - 1/3) < 0.001 for r in result)


def test_normalise_scores_single():
    result = _normalise_scores([500])
    assert result == [1.0]


# ── _rag_vote_score ───────────────────────────────────────────

def test_rag_vote_all_match():
    assert _rag_vote_score("e4", ["e4", "e4", "e4"]) == 1.0


def test_rag_vote_none_match():
    assert _rag_vote_score("e4", ["d4", "Nf3", "c4"]) == 0.0


def test_rag_vote_partial():
    score = _rag_vote_score("e4", ["e4", "d4", "e4"])
    assert abs(score - 2/3) < 0.001


def test_rag_vote_empty():
    assert _rag_vote_score("e4", []) == 0.0


# ── compute_consensus ─────────────────────────────────────────

def test_consensus_returns_string():
    result = compute_consensus(
        candidates=["e4", "d4", "Nf3"],
        stockfish_scores=[50, 30, 20],
        maia_probabilities=[0.4, 0.3, 0.3],
        rag_votes=["e4", "e4"],
        archetype="universal"
    )
    assert isinstance(result, str)
    assert result in ["e4", "d4", "Nf3"]


def test_consensus_empty_candidates_raises():
    with pytest.raises(ValueError):
        compute_consensus([], [], [], [])


def test_consensus_rag_dominance_for_attacker():
    # Attacker archetype weights RAG heavily (0.50)
    # e4 has strong RAG support → should win even with lower SF score
    result = compute_consensus(
        candidates=["e4", "d4"],
        stockfish_scores=[10, 100],   # d4 is engine-preferred
        maia_probabilities=[0.5, 0.5],
        rag_votes=["e4"] * 10,        # champion always played e4
        archetype="attacker"
    )
    assert result == "e4"


def test_consensus_sf_dominance_for_technician():
    # Endgame technician weights Stockfish heavily (0.60)
    result = compute_consensus(
        candidates=["Ke4", "Kd4"],
        stockfish_scores=[500, 10],   # Ke4 clearly better
        maia_probabilities=[0.5, 0.5],
        rag_votes=["Kd4"] * 5,        # champion preferred Kd4
        archetype="endgame_technician"
    )
    assert result == "Ke4"


def test_consensus_single_candidate():
    result = compute_consensus(
        candidates=["e4"],
        stockfish_scores=[100],
        maia_probabilities=[0.8],
        rag_votes=["e4"],
        archetype="universal"
    )
    assert result == "e4"


def test_consensus_unknown_archetype_uses_default():
    result = compute_consensus(
        candidates=["e4", "d4"],
        stockfish_scores=[50, 30],
        maia_probabilities=[0.4, 0.3],
        rag_votes=[],
        archetype="nonexistent_archetype"
    )
    assert result in ["e4", "d4"]


# ── get_archetype_weights ─────────────────────────────────────

def test_weights_sum_to_one_for_all_archetypes():
    for archetype, weights in ARCHETYPE_WEIGHTS.items():
        total = sum(weights.values())
        assert abs(total - 1.0) < 0.001, \
            f"{archetype} weights sum to {total}, not 1.0"


def test_default_weights_sum_to_one():
    assert abs(sum(DEFAULT_WEIGHTS.values()) - 1.0) < 0.001


def test_get_archetype_weights_known():
    weights = get_archetype_weights("attacker")
    assert weights["rag"] == 0.50


def test_get_archetype_weights_unknown():
    weights = get_archetype_weights("made_up")
    assert weights == DEFAULT_WEIGHTS
