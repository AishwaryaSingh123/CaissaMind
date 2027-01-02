"""Lazy ONNX Runtime evaluator loader (no PyTorch dependency at API runtime)."""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

from ml.encoding import encode_position
from ml.labels import target_to_cp_approx

_cached_session: Any = None
_cached_key: tuple[str, float] | None = None


def _get_session(model_path: Path) -> Any:
    global _cached_session, _cached_key
    mtime = model_path.stat().st_mtime
    key = (str(model_path.resolve()), mtime)
    if _cached_session is not None and _cached_key == key:
        return _cached_session
    try:
        import onnxruntime as ort
    except ImportError as exc:
        raise RuntimeError("onnxruntime is not installed.") from exc
    try:
        _cached_session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
    except Exception as exc:
        _cached_session = None
        _cached_key = None
        raise RuntimeError(f"Failed to load ONNX model: {exc}") from exc
    _cached_key = key
    return _cached_session


def evaluate_fen(fen: str, model_path: str | None = None) -> dict[str, Any]:
    """Evaluate a FEN string using C++ in-process (NN_BACKEND=cpp) or ONNX Runtime."""
    if os.getenv("NN_BACKEND", "onnx").strip().lower() == "cpp":
        from ml.cpp_runtime import evaluate_fen_cpp

        return evaluate_fen_cpp(fen, cmw_path=model_path or os.getenv("CM_CMW_PATH", ""))

    resolved = model_path if model_path is not None else os.getenv("NN_MODEL_PATH", "")
    if not resolved or not Path(resolved).is_file():
        raise FileNotFoundError("NN model file is missing or NN_MODEL_PATH is not configured.")

    session = _get_session(Path(resolved))
    features = encode_position(fen).reshape(1, -1)
    try:
        input_name = session.get_inputs()[0].name
        outputs = session.run(None, {input_name: features})
        score_norm = float(outputs[0][0][0])
    except Exception as exc:
        raise RuntimeError(f"ONNX inference failed: {exc}") from exc
    if not math.isfinite(score_norm):
        raise RuntimeError(f"ONNX model returned non-finite score: {score_norm!r}")
    import chess

    board = chess.Board(fen)
    return {
        "fen": fen,
        "score_norm": round(score_norm, 6),
        "score_cp_approx": target_to_cp_approx(score_norm),
        "side_to_move": "white" if board.turn == chess.WHITE else "black",
        "model_version": "v1",
        "experimental": True,
    }
