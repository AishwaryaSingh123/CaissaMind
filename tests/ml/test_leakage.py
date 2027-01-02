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


def test_transposition_and_duplicate_games_do_not_leak_across_splits() -> None:
    import chess

    from ml.encoding import canonical_fen_key

    # Different move orders reaching the exact same position + identical duplicate games.
    pgn = "\n\n".join(
        [
            '[Event "A1"]\n\n1. e4 e5 2. Nf3 Nc6 3. d4 exd4 4. Nxd4 Bc5 5. Be3 Qf6 *',
            '[Event "A2"]\n\n1. Nf3 Nc6 2. e4 e5 3. d4 exd4 4. Nxd4 Bc5 5. Be3 Qf6 *',
            '[Event "B1"]\n\n1. e4 e5 2. Nf3 Nc6 3. d4 exd4 4. Nxd4 Bc5 5. Be3 Qf6 *',
            '[Event "B2"]\n\n1. d4 d5 2. c4 e6 3. Nc3 Nf6 4. Bg5 Be7 5. e3 O-O *',
            '[Event "B3"]\n\n1. c4 e6 2. Nc3 Nf6 3. d4 d5 4. Bg5 Be7 5. e3 O-O *',
        ]
    )
    games = _read_games(pgn)
    rows = extract_deduplicated_positions(
        games, max_positions_per_game=20, min_ply=4, train_ratio=0.4, val_ratio=0.2, seed=3
    )
    key_splits: dict[str, set[str]] = {}
    for r in rows:
        key_splits.setdefault(r["fen_key"], set()).add(r["split"])
    assert all(len(s) == 1 for s in key_splits.values())

    # Castling rights preserved in canonical_fen_key; non-legal EP collapses to '-'.
    k_with = canonical_fen_key(chess.Board("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"))
    k_without = canonical_fen_key(chess.Board("r3k2r/8/8/8/8/8/8/R3K2R w - - 0 1"))
    assert k_with != k_without
    b_no_ep = chess.Board()
    b_no_ep.push_san("e4")
    assert b_no_ep.ep_square is not None and not b_no_ep.has_legal_en_passant()
    assert canonical_fen_key(b_no_ep).endswith(" -")
