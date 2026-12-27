"""Tests guaranteeing game-level split and zero cross-split FEN leakage."""

from __future__ import annotations

import io

import chess.pgn

from ml.dataset import extract_deduplicated_positions


def _read_games(pgn_text: str) -> list[tuple[int, chess.pgn.Game]]:
    stream = io.StringIO(pgn_text)
    games: list[tuple[int, chess.pgn.Game]] = []
    gid = 0
    while True:
        g = chess.pgn.read_game(stream)
        if g is None:
            break
        games.append((gid, g))
        gid += 1
    return games


def test_game_split_and_cross_split_dedup_prevents_leakage() -> None:
    # 10 games that ALL share the exact same opening moves (positions would leak without dedup!)
    opening = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6"
    pgn = "\n\n".join(
        f'[Event "G{i}"]\n\n{opening} {8 + 0}. c3 O-O 9. h3 Nb8 10. d4 Nbd7 *'
        for i in range(10)
    )
    games = _read_games(pgn)
    rows = extract_deduplicated_positions(games, max_positions_per_game=20, min_ply=8, seed=7)
    assert rows

    # Game IDs must belong to a single split each
    game_splits: dict[int, set[str]] = {}
    for r in rows:
        game_splits.setdefault(r["game_id"], set()).add(r["split"])
    assert all(len(s) == 1 for s in game_splits.values())

    # Normalized FEN keys must NEVER appear in more than one split
    key_splits: dict[str, set[str]] = {}
    for r in rows:
        key_splits.setdefault(r["fen_key"], set()).add(r["split"])
    assert all(len(s) == 1 for s in key_splits.values())
