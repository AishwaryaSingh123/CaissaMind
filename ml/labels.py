"""Label scaling and shared evaluation metrics (contracts.md §1)."""

from __future__ import annotations

import math
from typing import Any

import chess
import chess.engine
import numpy as np
from scipy.stats import spearmanr

MATE_CP = 10000
CLIP_CP = 1500
TANH_SCALE = 400.0


def score_to_cp_stm(score: chess.engine.PovScore, turn: chess.Color) -> int:
    """Convert a python-chess PovScore to centipawns from side-to-move's perspective.

    Matches contracts.md §1 literally: any forced mate maps to exact +/-10000 cp
    (instead of python-chess's default mate_score - mate_distance).
    """
    pov = score.pov(turn)
    if pov.is_mate():
        mate_moves = pov.mate()
        if mate_moves is None:
            return 0
        return MATE_CP if mate_moves > 0 else -MATE_CP
    cp = pov.score()
    if cp is None:
        return 0
    return int(cp)


def cp_to_target(cp: float) -> float:
    """Clip centipawns to [-1500, +1500] and scale to [-1, +1] via tanh(cp / 400.0)."""
    clipped = max(-CLIP_CP, min(CLIP_CP, float(cp)))
    return math.tanh(clipped / TANH_SCALE)


def target_to_cp_approx(y: float) -> int:
    """Approximate inverse mapping from scaled target y in (-1, 1) back to centipawns."""
    val = float(y)
    if not math.isfinite(val):
        raise ValueError(f"Target value must be finite, got {y!r}.")
    clamped = max(-0.9999, min(0.9999, val))
    return int(round(TANH_SCALE * math.atanh(clamped)))


def compute_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    """Compute shared evaluation metrics in scaled target units y in [-1, +1]."""
    yt = np.asarray(y_true, dtype=np.float64)
    yp = np.asarray(y_pred, dtype=np.float64)
    if yt.shape != yp.shape or yt.size == 0:
        raise ValueError("y_true and y_pred must be non-empty arrays with the same shape.")

    diff = yp - yt
    mae = float(np.mean(np.abs(diff)))
    rmse = float(np.sqrt(np.mean(diff * diff)))

    # Exact sign equality across {-1, 0, +1}.
    sign_matches = np.sign(yp) == np.sign(yt)
    sign_accuracy = float(np.mean(sign_matches))

    if np.all(yt == yt[0]) or np.all(yp == yp[0]):
        rho = 0.0
    else:
        stat = spearmanr(yt, yp).statistic
        rho = 0.0 if (stat is None or math.isnan(float(stat))) else float(stat)

    return {
        "mae": round(mae, 6),
        "rmse": round(rmse, 6),
        "sign_accuracy": round(sign_accuracy, 6),
        "spearman": round(rho, 6),
        "count": int(yt.size),
    }
