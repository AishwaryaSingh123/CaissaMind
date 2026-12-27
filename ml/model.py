"""ChessEvalMLP (780 -> 256 -> 32 -> 1) and shared-target baselines."""

from __future__ import annotations

import chess
import numpy as np
import torch
from scipy.optimize import minimize_scalar
from sklearn.linear_model import Ridge
from torch import nn

from ml.encoding import INPUT_SIZE

HIDDEN1_SIZE = 256
HIDDEN2_SIZE = 32
OUTPUT_SIZE = 1

_MATERIAL_VALUES = {
    chess.PAWN: 1.0,
    chess.KNIGHT: 3.0,
    chess.BISHOP: 3.0,
    chess.ROOK: 5.0,
    chess.QUEEN: 9.0,
    chess.KING: 0.0,
}


class ChessEvalMLP(nn.Module):
    """Compact MLP matching contracts.md §2: 780 -> 256 (ReLU) -> 32 (ReLU) -> 1 (tanh)."""

    def __init__(
        self,
        input_size: int = INPUT_SIZE,
        hidden1_size: int = HIDDEN1_SIZE,
        hidden2_size: int = HIDDEN2_SIZE,
    ) -> None:
        super().__init__()
        self.fc1 = nn.Linear(input_size, hidden1_size)
        self.act1 = nn.ReLU()
        self.fc2 = nn.Linear(hidden1_size, hidden2_size)
        self.act2 = nn.ReLU()
        self.fc3 = nn.Linear(hidden2_size, OUTPUT_SIZE)
        self.out_act = nn.Tanh()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.act1(self.fc1(x))
        x = self.act2(self.fc2(x))
        return self.out_act(self.fc3(x))


def material_diff_from_features(x: np.ndarray) -> np.ndarray:
    """Compute material balance (own - opp, P=1,N=3,B=3,R=5,Q=9) from encoded features."""
    arr = np.asarray(x, dtype=np.float32)
    weights = np.zeros(INPUT_SIZE, dtype=np.float32)
    for idx, val in enumerate((1.0, 3.0, 3.0, 5.0, 9.0, 0.0)):
        weights[idx * 64 : (idx + 1) * 64] = val
        weights[(idx + 6) * 64 : (idx + 7) * 64] = -val
    return arr @ weights


def material_diff_from_board(board: chess.Board) -> float:
    """Compute material balance from side-to-move's view directly from a chess.Board."""
    total = 0.0
    for piece in board.piece_map().values():
        val = _MATERIAL_VALUES[piece.piece_type]
        total += val if piece.color == board.turn else -val
    return total


class MaterialBaseline:
    """Baseline 1: tanh(alpha * material_diff), alpha fit on train split against target y."""

    def __init__(self, alpha: float = 0.25) -> None:
        self.alpha = float(alpha)

    def fit(self, x_train: np.ndarray, y_train: np.ndarray) -> "MaterialBaseline":
        mat = material_diff_from_features(x_train).astype(np.float64)
        yt = np.asarray(y_train, dtype=np.float64)

        def mse(alpha: float) -> float:
            pred = np.tanh(alpha * mat)
            return float(np.mean((pred - yt) ** 2))

        res = minimize_scalar(mse, bounds=(0.0, 2.0), method="bounded")
        self.alpha = float(res.x)
        return self

    def predict(self, x: np.ndarray) -> np.ndarray:
        mat = material_diff_from_features(x).astype(np.float64)
        return np.tanh(self.alpha * mat)


class LinearBaseline:
    """Baseline 2: Ridge linear regression on exact same 780-dim features and target y."""

    def __init__(self, alpha: float = 10.0) -> None:
        self.model = Ridge(alpha=alpha)

    def fit(self, x_train: np.ndarray, y_train: np.ndarray) -> "LinearBaseline":
        self.model.fit(x_train, y_train)
        return self

    def predict(self, x: np.ndarray) -> np.ndarray:
        return np.clip(self.model.predict(x), -1.0, 1.0)
