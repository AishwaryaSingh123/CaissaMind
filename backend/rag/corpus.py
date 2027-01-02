"""
Curated chess coaching knowledge corpus for RAG retrieval.

Wave: 3 | Used by local fallback and Qdrant vector store
"""

from __future__ import annotations

from typing import Any

CHESS_CONCEPTS_CORPUS: list[dict[str, Any]] = [
    {
        "id": 1,
        "topic": "center_control",
        "phase": "opening",
        "archetype": "Universal",
        "text": "Controlling the center squares e4, d4, e5, and d5 with pawns and minor pieces maximizes mobility, creates safe castling paths, and lets you pivot attacks toward either flank.",
    },
    {
        "id": 2,
        "topic": "king_safety_castling",
        "phase": "opening",
        "archetype": "Positional",
        "text": "Delaying castling while opening the center invites forcing checks and tactical sacrifices. Prioritize developing knights and bishops toward the center and tuck the king away before launching flank pawn pushes.",
    },
    {
        "id": 3,
        "topic": "carlsbad_minority_attack",
        "phase": "middlegame",
        "archetype": "Positional",
        "text": "In the Carlsbad pawn structure, White often executes a minority attack with b4-b5 to create a backward or isolated pawn weakness on the queenside while Black seeks kingside counterplay.",
    },
    {
        "id": 4,
        "topic": "hanging_pieces_blunder_check",
        "phase": "middlegame",
        "archetype": "Tactical",
        "text": "Before confirming every move, run a quick blunder check: list all undefended pieces, enemy checks, captures, and forcing threats. Most rating-deciding blunders come from skipping the opponent's reply.",
    },
    {
        "id": 5,
        "topic": "initiative_and_sacrifice",
        "phase": "middlegame",
        "archetype": "Attacker",
        "text": "When holding a lead in development or facing an uncastled king, calculate forcing sacrifices that open files toward the king. Evaluate initiative and piece activity alongside raw material.",
    },
    {
        "id": 6,
        "topic": "fork_pin_skewer_motifs",
        "phase": "middlegame",
        "archetype": "Tactical",
        "text": "Tactical motifs cluster around loose pieces and vulnerable kings. Scan for knight forks, absolute pins along files or diagonals, skewers through high-value pieces, and discovered attacks after every opponent move.",
    },
    {
        "id": 7,
        "topic": "rook_activity_endgame",
        "phase": "endgame",
        "archetype": "Endgame Specialist",
        "text": "Rooks belong behind passed pawns and on open files or the seventh rank. Passive rook defense usually loses; activate the king and rook together as material simplifies.",
    },
    {
        "id": 8,
        "topic": "opposition_pawn_endgame",
        "phase": "endgame",
        "archetype": "Endgame Specialist",
        "text": "In king and pawn endgames, seizing the opposition and activating the king ahead of the pawn are decisive. Calculate key squares accurately before trading off the last pair of pieces.",
    },
    {
        "id": 9,
        "topic": "time_trouble_stress",
        "phase": "middlegame",
        "archetype": "Universal",
        "text": "Under rising stress or low clock time, simplify your candidate list to two safe developing or improving moves rather than chasing speculative complications. Reset breathing and double-check loose pieces.",
    },
    {
        "id": 10,
        "topic": "sicilian_najdorf_dynamics",
        "phase": "opening",
        "archetype": "Attacker",
        "text": "In Sicilian positions, White targets the center and kingside via f3/g4 or rapid piece play, while Black builds queenside counterplay along the semi-open c-file with ...e5, ...Be6, and ...b5.",
    },
    {
        "id": 11,
        "topic": "prophylaxis_opponent_plan",
        "phase": "middlegame",
        "archetype": "Positional",
        "text": "Ask what your opponent wants to play if it were their turn again. Prophylactic moves neutralize counterplay before it becomes dangerous and force the opponent into passive squares.",
    },
    {
        "id": 12,
        "topic": "two_bishops_open_position",
        "phase": "endgame",
        "archetype": "Endgame Specialist",
        "text": "The bishop pair thrives in open positions with pawns on both flanks. Open diagonals systematically and avoid fixing pawns on the color of your remaining bishop.",
    },
]
