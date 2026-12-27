"""Parity and CLI validation tests for native/inference/cm_infer."""

from __future__ import annotations

import json
import os
import struct
import subprocess
from pathlib import Path

import numpy as np
import pytest

INPUT_SIZE = 780
HIDDEN1 = 256
HIDDEN2 = 32
OUTPUT = 1
CMW_MAGIC = b"CMW1"
CMW_VERSION = 1
CMW_ACT_ID = 1
CMW_HEADER_FMT = "<4sIIIIIII"
CMW_EXPECTED_FLOATS = (
    HIDDEN1 * INPUT_SIZE + HIDDEN1 + HIDDEN2 * HIDDEN1 + HIDDEN2 + OUTPUT * HIDDEN2 + OUTPUT
)


def _find_binary() -> Path | None:
    env = os.getenv("INFERENCE_CPP_BIN")
    if env and Path(env).is_file():
        return Path(env)
    candidate = Path(__file__).resolve().parents[2] / "native" / "inference" / "build" / "cm_infer"
    if candidate.is_file():
        return candidate
    return None


def _write_synthetic_cmw(path: Path, seed: int = 7) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    weights = {
        "w1": (rng.standard_normal((HIDDEN1, INPUT_SIZE)) * 0.05).astype("<f4"),
        "b1": (rng.standard_normal((HIDDEN1,)) * 0.05).astype("<f4"),
        "w2": (rng.standard_normal((HIDDEN2, HIDDEN1)) * 0.05).astype("<f4"),
        "b2": (rng.standard_normal((HIDDEN2,)) * 0.05).astype("<f4"),
        "w3": (rng.standard_normal((OUTPUT, HIDDEN2)) * 0.05).astype("<f4"),
        "b3": (rng.standard_normal((OUTPUT,)) * 0.05).astype("<f4"),
    }
    header = struct.pack(
        CMW_HEADER_FMT, CMW_MAGIC, CMW_VERSION, INPUT_SIZE, HIDDEN1, HIDDEN2, OUTPUT, CMW_ACT_ID, 0
    )
    payload = np.concatenate([v.reshape(-1) for v in weights.values()])
    assert payload.size == CMW_EXPECTED_FLOATS
    path.write_bytes(header + payload.tobytes())
    return weights


def _ref_forward(w: dict[str, np.ndarray], active: list[int]) -> float:
    x = np.zeros((INPUT_SIZE,), dtype=np.float32)
    x[active] = 1.0
    h1 = np.maximum(0.0, w["w1"] @ x + w["b1"])
    h2 = np.maximum(0.0, w["w2"] @ h1 + w["b2"])
    out = float((w["w3"] @ h2 + w["b3"])[0])
    return float(np.tanh(out))


@pytest.fixture
def cm_infer_bin() -> Path:
    binary = _find_binary()
    if binary is None:
        pytest.fail("cm_infer binary not found (set INFERENCE_CPP_BIN or build native/inference/build/cm_infer).")
    return binary


def test_cm_infer_parity_all_backends(cm_infer_bin: Path, tmp_path: Path) -> None:
    cmw_path = tmp_path / "weights.cmw"
    w = _write_synthetic_cmw(cmw_path, seed=42)
    cases = [[], [0, 12, 64, 768, 771, 775], [3, 17, 99, 250, 500, 767, 779]]
    for backend in ("scalar", "sparse", "avx2", "auto"):
        for active in cases:
            dense = [1 if i in active else 0 for i in range(INPUT_SIZE)]
            proc = subprocess.run(
                [str(cm_infer_bin), "--weights", str(cmw_path), "--features", json.dumps(dense), "--backend", backend],
                capture_output=True,
                text=True,
                check=False,
            )
            assert proc.returncode == 0, proc.stderr
            out = json.loads(proc.stdout.strip())
            assert set(out.keys()) == {"score_norm", "backend", "elapsed_us"}
            expected = _ref_forward(w, active)
            assert abs(out["score_norm"] - expected) < 1e-5, f"{backend}: {out['score_norm']} vs {expected}"

            # Sparse JSON object must match dense result.
            sproc = subprocess.run(
                [
                    str(cm_infer_bin),
                    "--weights",
                    str(cmw_path),
                    "--features",
                    json.dumps({"indices": active}),
                    "--backend",
                    backend,
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            assert sproc.returncode == 0, sproc.stderr
            sout = json.loads(sproc.stdout.strip())
            assert abs(sout["score_norm"] - expected) < 1e-5


def test_cm_infer_rejects_non_binary_and_corrupt_inputs(cm_infer_bin: Path, tmp_path: Path) -> None:
    cmw_path = tmp_path / "weights.cmw"
    _write_synthetic_cmw(cmw_path, seed=1)

    for bad_val in (0.5, -1, 2, "1", True):
        arr = [0] * INPUT_SIZE
        arr[10] = bad_val
        proc = subprocess.run(
            [str(cm_infer_bin), "--weights", str(cmw_path), "--features", json.dumps(arr)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 2, f"Expected exit 2 for {bad_val!r}, got {proc.returncode}"

    for bad_sparse in ('{"indices":[-1]}', '{"indices":[780]}', '{"indices":[4,4]}', '{"bad":[1]}'):
        proc = subprocess.run(
            [str(cm_infer_bin), "--weights", str(cmw_path), "--features", bad_sparse],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 2, f"Expected exit 2 for {bad_sparse}, got {proc.returncode}"

    # Corrupt weight file -> exit 2; missing file -> exit 1.
    bad_cmw = tmp_path / "bad.cmw"
    bad_cmw.write_bytes(b"NOPE" + b"\x00" * 50)
    proc = subprocess.run(
        [str(cm_infer_bin), "--weights", str(bad_cmw), "--features", '{"indices":[0]}'],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2

    proc_miss = subprocess.run(
        [str(cm_infer_bin), "--weights", str(tmp_path / "missing.cmw"), "--features", '{"indices":[0]}'],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_miss.returncode == 1
