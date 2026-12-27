"""Canonical 780-dim side-to-move chess position feature encoder (contracts.md §1)."""

from __future__ import annotations

import chess
import numpy as np

INPUT_SIZE = 780  # 768 piece-square + 4 castling + 8 en passant file one-hot
PIECE_PLANE_OFFSET = 0
CASTLING_OFFSET = 768
EP_OFFSET = 772

# Piece type order: P=0, N=1, B=2, R=3, Q=4, K=5 (own: 0..5, opponent: 6..11)
_PIECE_TYPE_TO_OFFSET = {
    chess.PAWN: 0,
    chess.KNIGHT: 1,
    chess.BISHOP: 2,
    chess.ROOK: 3,
    chess.QUEEN: 4,
    chess.KING: 5,
}


def _as_board(board_or_fen: chess.Board | str) -> chess.Board:
    if isinstance(board_or_fen, chess.Board):
        return board_or_fen
    if not isinstance(board_or_fen, str) or not board_or_fen.strip():
        raise ValueError("FEN must be a non-empty string.")
    return chess.Board(board_or_fen)


def encode_sparse_indices(board_or_fen: chess.Board | str) -> list[int]:
    """Return sorted active feature indices in [0, 780) from side-to-move's view.

    When Black is to move, ranks are mirrored vertically (rank -> 7 - rank) and
    piece colors are swapped so "own" is always at ranks 0..1. En passant file
    is set ONLY when a legal en passant capture exists (board.has_legal_en_passant()).
    """
    board = _as_board(board_or_fen)
    own_color = board.turn
    flip_rank = own_color == chess.BLACK

    indices: list[int] = []

    for square, piece in board.piece_map().items():
        rank = chess.square_rank(square)
        file_idx = chess.square_file(square)
        if flip_rank:
            rank = 7 - rank
        type_idx = _PIECE_TYPE_TO_OFFSET[piece.piece_type]
        if piece.color != own_color:
            type_idx += 6
        indices.append(PIECE_PLANE_OFFSET + type_idx * 64 + rank * 8 + file_idx)

    opp_color = not own_color
    if board.has_kingside_castling_rights(own_color):
        indices.append(CASTLING_OFFSET + 0)
    if board.has_queenside_castling_rights(own_color):
        indices.append(CASTLING_OFFSET + 1)
    if board.has_kingside_castling_rights(opp_color):
        indices.append(CASTLING_OFFSET + 2)
    if board.has_queenside_castling_rights(opp_color):
        indices.append(CASTLING_OFFSET + 3)

    if board.ep_square is not None and board.has_legal_en_passant():
        ep_file = chess.square_file(board.ep_square)
        indices.append(EP_OFFSET + ep_file)

    indices.sort()
    return indices


def encode_position(board_or_fen: chess.Board | str) -> np.ndarray:
    """Return dense float32 feature vector of shape (780,) with values in {0.0, 1.0}."""
    vec = np.zeros(INPUT_SIZE, dtype=np.float32)
    for idx in encode_sparse_indices(board_or_fen):
        vec[idx] = 1.0
    return vec


def canonical_fen_key(board: chess.Board) -> str:
    """Normalized FEN key for cross-split deduplication (pieces, turn, castling, legal EP)."""
    ep = chess.square_name(board.ep_square) if (board.ep_square is not None and board.has_legal_en_passant()) else "-"
    return f"{board.board_fen()} {'w' if board.turn else 'b'} {board.castling_xfen()} {ep}"
