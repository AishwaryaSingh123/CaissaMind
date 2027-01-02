"""Tests for ml.encoding and ml.labels (contracts.md §1)."""

from __future__ import annotations

import math

import chess
import chess.engine
import numpy as np
import pytest

from ml.encoding import CASTLING_OFFSET, EP_OFFSET, INPUT_SIZE, encode_position, encode_sparse_indices
from ml.labels import CLIP_CP, MATE_CP, compute_metrics, cp_to_target, score_to_cp_stm, target_to_cp_approx


def test_starting_position_encoding() -> None:
    vec = encode_position(chess.STARTING_FEN)
    assert vec.shape == (INPUT_SIZE,)
    assert vec.dtype == np.float32
    assert set(np.unique(vec)).issubset({0.0, 1.0})
    # 32 pieces + 4 castling rights + 0 en passant = 36 active features
    assert int(vec.sum()) == 36
    assert np.all(vec[CASTLING_OFFSET : CASTLING_OFFSET + 4] == 1.0)
    assert np.all(vec[EP_OFFSET : EP_OFFSET + 8] == 0.0)
    # White pawn on e2: own pawn (0) * 64 + rank 1 * 8 + file 4 = 12
    assert vec[12] == 1.0


def test_black_to_move_mirror_symmetry() -> None:
    white_board = chess.Board()
    white_board.push_san("e4")  # now Black to move
    mirrored = white_board.mirror()  # White to move with identical relative position

    assert np.array_equal(encode_position(white_board), encode_position(mirrored))
    assert encode_sparse_indices(white_board) == encode_sparse_indices(mirrored)


def test_en_passant_only_when_legal_capture_exists() -> None:
    # Double pawn push e4 WITHOUT any Black pawn on d4/f4 -> NOT legal EP
    no_ep = chess.Board()
    no_ep.push_san("e4")
    assert no_ep.ep_square is not None
    assert not no_ep.has_legal_en_passant()
    vec_no_ep = encode_position(no_ep)
    assert np.all(vec_no_ep[EP_OFFSET : EP_OFFSET + 8] == 0.0)

    # Legal EP: Black pawn on d4, White plays e2-e4 -> legal EP on file e (index 4)
    with_ep = chess.Board("4k3/8/8/8/3p4/8/4P3/4K3 w - - 0 1")
    with_ep.push_san("e4")
    assert with_ep.has_legal_en_passant()
    vec_with_ep = encode_position(with_ep)
    assert vec_with_ep[EP_OFFSET + 4] == 1.0
    assert int(vec_with_ep[EP_OFFSET : EP_OFFSET + 8].sum()) == 1


def test_invalid_fen_raises() -> None:
    with pytest.raises(ValueError):
        encode_position("")
    with pytest.raises(ValueError):
        encode_position("not-a-valid-fen")


def test_label_scaling_and_side_to_move_pov() -> None:
    # Mate +3 for White from White's view -> +10000; from Black's view -> -10000
    mate_white = chess.engine.PovScore(chess.engine.Mate(3), chess.WHITE)
    assert score_to_cp_stm(mate_white, chess.WHITE) == MATE_CP
    assert score_to_cp_stm(mate_white, chess.BLACK) == -MATE_CP

    assert math.isclose(cp_to_target(0), 0.0, abs_tol=1e-9)
    assert math.isclose(cp_to_target(MATE_CP), math.tanh(CLIP_CP / 400.0), abs_tol=1e-9)
    assert math.isclose(cp_to_target(-MATE_CP), math.tanh(-CLIP_CP / 400.0), abs_tol=1e-9)
    assert abs(target_to_cp_approx(cp_to_target(300)) - 300) <= 1

    m = compute_metrics(np.array([-0.5, 0.0, 0.5]), np.array([-0.4, 0.0, 0.6]))
    assert math.isclose(m["mae"], (0.1 + 0.0 + 0.1) / 3.0, abs_tol=1e-5)
    assert m["sign_accuracy"] == 1.0
    assert m["spearman"] == 1.0


def test_pinned_en_passant_not_encoded() -> None:
    # White king on a5, Black rook on h5, Black pawn d7->d5 next to White pawn e5:
    # horizontal pin makes e5xd6 e.p. illegal even though ep_square == d6.
    board = chess.Board("4k3/3p4/8/K3P2r/8/8/8/8 b - - 0 1")
    board.push_san("d5")
    assert board.ep_square == chess.D6
    assert not board.has_legal_en_passant()
    vec = encode_position(board)
    assert np.all(vec[EP_OFFSET : EP_OFFSET + 8] == 0.0)


def test_all_castling_subsets_and_black_castling_swap() -> None:
    for mask in range(16):
        rights = "".join(
            ch for bit, ch in ((1, "K"), (2, "Q"), (4, "k"), (8, "q")) if mask & bit
        ) or "-"
        # White to move: [own K, own Q, opp K, opp Q] = [K, Q, k, q]
        bw = chess.Board(f"r3k2r/8/8/8/8/8/8/R3K2R w {rights} - 0 1")
        vw = encode_position(bw)
        assert list(vw[CASTLING_OFFSET : CASTLING_OFFSET + 4]) == [
            float(bool(mask & 1)),
            float(bool(mask & 2)),
            float(bool(mask & 4)),
            float(bool(mask & 8)),
        ]
        # Black to move: [own K, own Q, opp K, opp Q] = [k, q, K, Q]
        bb = chess.Board(f"r3k2r/8/8/8/8/8/8/R3K2R b {rights} - 0 1")
        vb = encode_position(bb)
        assert list(vb[CASTLING_OFFSET : CASTLING_OFFSET + 4]) == [
            float(bool(mask & 4)),
            float(bool(mask & 8)),
            float(bool(mask & 1)),
            float(bool(mask & 2)),
        ]


def test_checkmate_stalemate_promotion_sparse_match_and_black_ep_mirror() -> None:
    fens = [
        "7k/6Q1/6K1/8/8/8/8/8 b - - 0 1",          # stalemate
        "7k/6Q1/5K2/8/8/8/8/8 b - - 0 1",          # checkmate
        "4k3/8/8/8/8/8/8/Q3K3 w - - 0 1",          # post-promotion queen
    ]
    for fen in fens:
        vec = encode_position(fen)
        sparse = encode_sparse_indices(fen)
        rebuilt = np.zeros(INPUT_SIZE, dtype=np.float32)
        rebuilt[sparse] = 1.0
        assert np.array_equal(vec, rebuilt)
        assert len(sparse) <= 37

    # Black to move with legal EP capture matches mirrored White-to-move board.
    b = chess.Board("4k3/8/8/8/3p4/8/4P3/4K3 w - - 0 1")
    b.push_san("e4")
    assert b.turn == chess.BLACK and b.has_legal_en_passant()
    assert np.array_equal(encode_position(b), encode_position(b.mirror()))
    assert encode_sparse_indices(b) == encode_sparse_indices(b.mirror())
