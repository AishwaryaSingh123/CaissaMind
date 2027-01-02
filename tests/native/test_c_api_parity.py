"""Wave 7 tests for in-process C-ABI shared library (libcm_inference.so)."""

from __future__ import annotations

import os
import struct
from pathlib import Path

import numpy as np
import pytest

from ml.cpp_runtime import CppEvalEngine, evaluate_fen_cpp

_LIB_PATH = os.getenv("CM_INFER_LIB", "native/inference/build/libcm_inference.so")


def _write_synthetic_cmw(path: Path, seed: int = 123) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, float]:
    rng = np.random.default_rng(seed)
    w1 = rng.normal(0, 0.05, size=(256, 780)).astype(np.float32)
    b1 = rng.normal(0, 0.05, size=(256,)).astype(np.float32)
    w2 = rng.normal(0, 0.05, size=(32, 256)).astype(np.float32)
    b2 = rng.normal(0, 0.05, size=(32,)).astype(np.float32)
    w3 = rng.normal(0, 0.05, size=(32,)).astype(np.float32)
    b3 = float(np.float32(0.02))
    header = b"CMW1" + struct.pack("<7I", 1, 780, 256, 32, 1, 1, 0)
    payload = b"".join(arr.tobytes() for arr in (w1, b1, w2, b2, w3)) + struct.pack("<f", b3)
    path.write_bytes(header + payload)
    return w1, b1, w2, b2, w3, b3


def _numpy_forward(indices: np.ndarray, w1, b1, w2, b2, w3, b3) -> float:
    x = np.zeros(780, dtype=np.float32)
    x[indices] = 1.0
    h1 = np.maximum(0.0, w1 @ x + b1)
    h2 = np.maximum(0.0, w2 @ h1 + b2)
    return float(np.tanh(w3 @ h2 + b3))


@pytest.mark.skipif(not Path(_LIB_PATH).is_file(), reason="libcm_inference.so not built in this environment")
def test_c_api_parity_and_bounds(tmp_path: Path):
    cmw = tmp_path / "synth.cmw"
    weights = _write_synthetic_cmw(cmw)
    engine = CppEvalEngine(cmw, lib_path=_LIB_PATH)
    try:
        idx = np.array([0, 12, 63, 250, 768, 779], dtype=np.uint16)
        ref = _numpy_forward(idx, *weights)
        for backend in ("scalar", "sparse", "avx2", "auto"):
            val = engine.eval_indices(idx, backend=backend)
            assert abs(val - ref) < 1e-5, f"{backend}: {val} vs {ref}"

        # Invalid index >= 780
        with pytest.raises(ValueError):
            engine.eval_indices(np.array([780], dtype=np.uint16))

        # Duplicate index
        with pytest.raises(ValueError):
            engine.eval_indices(np.array([5, 5], dtype=np.uint16))

        # Invalid backend name
        with pytest.raises(ValueError):
            engine.eval_indices(idx, backend="neon")

        # Full FEN wrapper
        fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
        out = evaluate_fen_cpp(fen, cmw_path=str(cmw), lib_path=_LIB_PATH)
        assert out["backend"].startswith("cpp:")
        assert -1.0 <= out["score_norm"] <= 1.0
        assert out["side_to_move"] == "black"
    finally:
        engine.close()
