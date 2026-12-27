"""
TECHNICAL: Weighted voting system for champion coach move selection.
           Given N engine-evaluated candidate moves, Maia human
           probabilities, and RAG-sourced champion game votes,
           computes a weighted consensus score and returns the
           single winning move. Weights are adjustable per archetype.
PLAIN ENGLISH: When the coach needs to recommend ONE move, this
               combines votes from the chess engine, the human
               behaviour model, and the champion's historical games
               to pick the move that best matches that champion's style.
               For example Tal's coach picks more aggressive moves
               while Kramnik's picks more positional ones.
Phase: 4 | Sprint: 4-1
"""
import logging
from backend.chess_engine.san_validator import SANValidator, SANValidationError

logger = logging.getLogger(__name__)

# Default weights: Stockfish eval, Maia probability, RAG champion vote
DEFAULT_WEIGHTS = {
    "stockfish": 0.40,
    "maia": 0.30,
    "rag": 0.30
}

# Per-archetype weight overrides
ARCHETYPE_WEIGHTS = {
    "attacker": {
        "stockfish": 0.25,
        "maia": 0.25,
        "rag": 0.50      # champion game history dominates for attackers
    },
    "strategic_positionalist": {
        "stockfish": 0.55,
        "maia": 0.25,
        "rag": 0.20      # engine eval dominates for positional players
    },
    "defensive_fortress": {
        "stockfish": 0.50,
        "maia": 0.35,
        "rag": 0.15
    },
    "endgame_technician": {
        "stockfish": 0.60,
        "maia": 0.20,
        "rag": 0.20
    },
    "squeezer": {
        "stockfish": 0.45,
        "maia": 0.30,
        "rag": 0.25
    },
    "creative_intuitive": {
        "stockfish": 0.20,
        "maia": 0.20,
        "rag": 0.60      # pure champion style for creative players
    },
    "calculation_monster": {
        "stockfish": 0.60,
        "maia": 0.20,
        "rag": 0.20
    },
    "dynamic_tacticalist": {
        "stockfish": 0.35,
        "maia": 0.25,
        "rag": 0.40
    },
    "universal": {
        "stockfish": 0.40,
        "maia": 0.30,
        "rag": 0.30      # balanced for universal players
    },
    "preparation_specialist": {
        "stockfish": 0.50,
        "maia": 0.20,
        "rag": 0.30
    },
}


def _normalise_scores(scores: list[float]) -> list[float]:
    """
    TECHNICAL: Normalises a list of scores to sum to 1.0.
               Handles all-zero case by returning uniform distribution.
    PLAIN ENGLISH: Converts raw scores into proportions that add up
                   to 100% so they can be compared fairly.
    Phase: 4 | Sprint: 4-1
    """
    total = sum(scores)
    if total == 0:
        n = len(scores)
        return [1.0 / n] * n if n > 0 else []
    return [s / total for s in scores]


def _rag_vote_score(move: str, rag_votes: list[str]) -> float:
    """
    TECHNICAL: Returns fraction of RAG-sourced champion game moves
               that match the given SAN move. Simple frequency count.
    PLAIN ENGLISH: Returns how often the champion played this exact
                   move in similar historical positions. 1.0 means
                   always, 0.0 means never.
    Phase: 4 | Sprint: 4-1
    """
    if not rag_votes:
        return 0.0
    matches = sum(1 for v in rag_votes if v == move)
    return matches / len(rag_votes)


def compute_consensus(
    candidates: list[str],
    stockfish_scores: list[float],
    maia_probabilities: list[float],
    rag_votes: list[str],
    archetype: str = "universal"
) -> str:
    """
    TECHNICAL: Main consensus function. Validates all candidate moves
               as SAN. Normalises Stockfish scores (centipawns → 0-1).
               Computes weighted sum per candidate. Returns candidate
               with highest weighted score. Falls back to first
               candidate if consensus fails.
    PLAIN ENGLISH: Given several candidate moves from different sources,
                   picks the one that best matches the champion's style
                   by combining engine score, human likelihood, and
                   historical champion preference.
    Args:
        candidates: SAN move strings to evaluate
        stockfish_scores: Centipawn scores per candidate (higher=better)
        maia_probabilities: Human play probability per candidate (0-1)
        rag_votes: SAN moves from champion's historical games (may repeat)
        archetype: Player archetype string for weight selection
    Returns:
        Single SAN move string — the consensus winner
    Raises:
        ValueError: if candidates list is empty
    Phase: 4 | Sprint: 4-1
    """
    if not candidates:
        raise ValueError("candidates list cannot be empty")

    validator = SANValidator()

    # Validate all candidates
    valid_candidates = []
    valid_sf_scores = []
    valid_maia_probs = []

    for i, move in enumerate(candidates):
        try:
            # Basic format check only — no FEN available here
            if not move or len(move) < 2:
                continue
            if validator.is_long_algebraic(move) or validator.is_spoken_form(move):
                continue
            valid_candidates.append(move)
            sf_score = stockfish_scores[i] if i < len(stockfish_scores) else 0.0
            maia_prob = maia_probabilities[i] if i < len(maia_probabilities) else 0.0
            valid_sf_scores.append(float(sf_score))
            valid_maia_probs.append(max(0.0, maia_prob))
        except (IndexError, SANValidationError):
            continue

    if not valid_candidates:
        logger.warning("No valid candidates after filtering — returning first input")
        return candidates[0]

    # Shift Stockfish scores relative to the worst candidate so large
    # eval gaps stay large after normalisation (a flat +1000 offset
    # would compress 500cp vs 10cp into nearly equal weights).
    min_sf = min(valid_sf_scores)
    valid_sf_scores = [s - min_sf for s in valid_sf_scores]

    # Get weights for this archetype
    weights = ARCHETYPE_WEIGHTS.get(archetype, DEFAULT_WEIGHTS)

    # Normalise each score source
    norm_sf = _normalise_scores(valid_sf_scores)
    norm_maia = _normalise_scores(valid_maia_probs)

    # Compute RAG scores per candidate
    rag_raw = [_rag_vote_score(m, rag_votes) for m in valid_candidates]
    norm_rag = _normalise_scores(rag_raw)

    # Compute weighted total per candidate
    final_scores = []
    for i, move in enumerate(valid_candidates):
        score = (
            norm_sf[i] * weights["stockfish"] +
            norm_maia[i] * weights["maia"] +
            norm_rag[i] * weights["rag"]
        )
        final_scores.append((score, move))
        logger.debug(
            f"Consensus: {move} → "
            f"sf={norm_sf[i]:.3f} maia={norm_maia[i]:.3f} "
            f"rag={norm_rag[i]:.3f} total={score:.3f}"
        )

    # Return move with highest weighted score
    winner = max(final_scores, key=lambda x: x[0])
    logger.info(
        f"Consensus winner: {winner[1]} "
        f"(score={winner[0]:.3f}, archetype={archetype})"
    )
    return winner[1]


def get_archetype_weights(archetype: str) -> dict:
    """
    TECHNICAL: Returns the weight dict for a given archetype.
               Returns DEFAULT_WEIGHTS if archetype not found.
    PLAIN ENGLISH: Returns how much each vote source counts
                   for a given playing style.
    Phase: 4 | Sprint: 4-1
    """
    return ARCHETYPE_WEIGHTS.get(archetype, DEFAULT_WEIGHTS)
