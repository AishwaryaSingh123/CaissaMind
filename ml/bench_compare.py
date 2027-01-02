"""Same-CPU benchmark comparing single-thread ONNX Runtime vs in-process C++17 CMW1.

Usage:
  python -m ml.bench_compare --lib native/inference/build/libcm_inference.so [--positions 1000] [--runs 5]
  python -m ml.bench_compare --lib ... --cmw path/to/eval_model.cmw --onnx path/to/eval_model.onnx
"""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from pathlib import Path

import numpy as np

from ml.cpp_runtime import CppEvalEngine
from ml.export import export_cmw, export_onnx
from ml.model import ChessEvalMLP


def _percentile(values: list[float], p: float) -> float:
    s = sorted(values)
    idx = p * (len(s) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(s) - 1)
    frac = idx - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def _make_synthetic_inputs(count: int, seed: int = 7) -> tuple[np.ndarray, list[np.ndarray]]:
    rng = np.random.default_rng(seed)
    dense = np.zeros((count, 780), dtype=np.float32)
    sparse: list[np.ndarray] = []
    for i in range(count):
        k = int(rng.integers(12, 34))
        idx = np.sort(rng.choice(780, size=k, replace=False)).astype(np.uint16)
        dense[i, idx] = 1.0
        sparse.append(idx)
    return dense, sparse


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lib", required=True, help="Path to libcm_inference.so")
    parser.add_argument("--cmw", default="", help="Optional real .cmw file")
    parser.add_argument("--onnx", default="", help="Optional real .onnx file")
    parser.add_argument("--positions", type=int, default=1000)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--warmup", type=int, default=1)
    args = parser.parse_args()

    import onnxruntime as ort

    tmp_dir = tempfile.TemporaryDirectory()
    try:
        if args.cmw and args.onnx:
            cmw_path = Path(args.cmw)
            onnx_path = Path(args.onnx)
        else:
            model = ChessEvalMLP()
            model.eval()
            cmw_path = Path(tmp_dir.name) / "bench.cmw"
            onnx_path = Path(tmp_dir.name) / "bench.onnx"
            export_cmw(model, cmw_path)
            export_onnx(model, onnx_path)

        dense, sparse = _make_synthetic_inputs(args.positions)

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        sess = ort.InferenceSession(str(onnx_path), sess_options=opts, providers=["CPUExecutionProvider"])
        inp_name = sess.get_inputs()[0].name

        for _ in range(args.warmup):
            for i in range(args.positions):
                sess.run(None, {inp_name: dense[i : i + 1]})

        ort_times: list[float] = []
        ort_scores = np.zeros(args.positions, dtype=np.float32)
        for _ in range(args.runs):
            t0 = time.perf_counter()
            for i in range(args.positions):
                ort_scores[i] = float(sess.run(None, {inp_name: dense[i : i + 1]})[0][0][0])
            ort_times.append((time.perf_counter() - t0) * 1e6 / args.positions)

        ort_med = _percentile(ort_times, 0.50)
        results = [
            {
                "backend": "onnxruntime_1thread",
                "median_us": round(ort_med, 4),
                "p95_us": round(_percentile(ort_times, 0.95), 4),
                "speedup_vs_ort": 1.0,
                "max_abs_diff_vs_ort": 0.0,
            }
        ]

        has_avx2 = False
        engine = CppEvalEngine(cmw_path, lib_path=args.lib)
        try:
            has_avx2 = engine.has_avx2_fma()
            for backend in ("scalar", "sparse", "avx2"):
                actual = engine.resolve_backend(backend)
                for _ in range(args.warmup):
                    for idx in sparse:
                        engine.eval_indices(idx, backend=backend)

                times: list[float] = []
                scores = np.zeros(args.positions, dtype=np.float32)
                for _ in range(args.runs):
                    t0 = time.perf_counter()
                    for i, idx in enumerate(sparse):
                        scores[i] = engine.eval_indices(idx, backend=backend)
                    times.append((time.perf_counter() - t0) * 1e6 / args.positions)

                med = _percentile(times, 0.50)
                diff = float(np.max(np.abs(scores - ort_scores)))
                results.append(
                    {
                        "backend": f"cpp_inproc:{actual}",
                        "median_us": round(med, 4),
                        "p95_us": round(_percentile(times, 0.95), 4),
                        "speedup_vs_ort": round(ort_med / med, 2) if med > 0 else 0.0,
                        "max_abs_diff_vs_ort": float(f"{diff:.3e}"),
                    }
                )
        finally:
            engine.close()

        print(json.dumps({"positions": args.positions, "runs": args.runs, "has_avx2_fma": has_avx2, "results": results}, indent=2))
        return 0
    finally:
        tmp_dir.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
