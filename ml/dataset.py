"""Dataset extraction, game-level split, FEN deduplication, and Stockfish labelling."""

from __future__ import annotations

import io
import json
import random
from pathlib import Path
from typing import Iterable, Iterator

import chess
import chess.engine
import chess.pgn

from ml.encoding import canonical_fen_key
from ml.labels import cp_to_target, score_to_cp_stm


def iter_pgn_games(pgn_path: str | Path, max_games: int | None = None) -> Iterator[tuple[int, chess.pgn.Game]]:
    """Read games from plain `.pgn` or Zstandard-compressed `.pgn.zst` file."""
    path = Path(pgn_path)
    if path.suffix == ".zst":
        import zstandard as zstd

        with path.open("rb") as fh:
            dctx = zstd.ZstdDecompressor()
            with dctx.stream_reader(fh) as reader:
                text_stream = io.TextIOWrapper(reader, encoding="utf-8", errors="replace")
                count = 0
                while max_games is None or count < max_games:
                    game = chess.pgn.read_game(text_stream)
                    if game is None:
                        break
                    yield count, game
                    count += 1
    else:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            count = 0
            while max_games is None or count < max_games:
                game = chess.pgn.read_game(fh)
                if game is None:
                    break
                yield count, game
                count += 1


def split_game_ids(
    game_ids: Iterable[int],
    *,
    train_ratio: float = 0.8,
    val_ratio: float = 0.1,
    seed: int = 42,
) -> dict[int, str]:
    """Deterministically assign each game ID to train/val/test BEFORE sampling positions."""
    ids = list(dict.fromkeys(game_ids))
    rng = random.Random(seed)
    rng.shuffle(ids)
    n = len(ids)
    n_train = int(round(n * train_ratio))
    n_val = int(round(n * val_ratio))

    mapping: dict[int, str] = {}
    for idx, gid in enumerate(ids):
        if idx < n_train:
            mapping[gid] = "train"
        elif idx < n_train + n_val:
            mapping[gid] = "val"
        else:
            mapping[gid] = "test"
    return mapping


def extract_deduplicated_positions(
    games: list[tuple[int, chess.pgn.Game]],
    *,
    max_positions_per_game: int = 10,
    min_ply: int = 8,
    train_ratio: float = 0.8,
    val_ratio: float = 0.1,
    seed: int = 42,
) -> list[dict]:
    """Extract positions with game-level split and cross-split normalized FEN deduplication."""
    split_map = split_game_ids([gid for gid, _ in games], train_ratio=train_ratio, val_ratio=val_ratio, seed=seed)
    rng = random.Random(seed)
    seen_keys: set[str] = set()
    rows: list[dict] = []

    for gid, game in games:
        board = game.board()
        candidates: list[chess.Board] = []
        for ply, move in enumerate(game.mainline_moves(), start=1):
            board.push(move)
            if ply >= min_ply and not board.is_game_over():
                candidates.append(board.copy(stack=False))
        if len(candidates) > max_positions_per_game:
            candidates = rng.sample(candidates, max_positions_per_game)
        split = split_map[gid]
        for pos in candidates:
            key = canonical_fen_key(pos)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            rows.append({"game_id": gid, "split": split, "fen": pos.fen(), "fen_key": key})
    return rows


def label_positions_with_stockfish(
    positions: list[dict],
    stockfish_path: str,
    *,
    depth: int = 8,
) -> list[dict]:
    """Label extracted positions at fixed Stockfish depth (side-to-move POV)."""
    labelled: list[dict] = []
    with chess.engine.SimpleEngine.popen_uci(stockfish_path) as engine:
        for row in positions:
            board = chess.Board(row["fen"])
            info = engine.analyse(board, chess.engine.Limit(depth=depth))
            cp = score_to_cp_stm(info["score"], board.turn)
            labelled.append(
                {
                    **row,
                    "cp_stm": cp,
                    "target_y": cp_to_target(cp),
                    "depth": depth,
                }
            )
    return labelled


def save_jsonl(rows: list[dict], output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, separators=(",", ":")) + "\n")
    return path
