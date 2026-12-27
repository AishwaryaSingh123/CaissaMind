# CaissaMinds Handoff Log

- **Branch:** `feat/nn-evaluator` (worktree: `C:\Users\aishw\OneDrive\Desktop\caissaminds-wt-part-b`)
- **Base:** `merge/integration` (`c8725c3`)
- **Parallel branch:** `feat/cpp-replay-detector` (`a9a264c`, local defect fixes verified; awaiting user push approval)
- **Workspace checkout:** `remake` (`e134efa`) — left untouched with 9 untracked paths and uncommitted `master-parallel.md`

## Done (Part B — Local Commits, Not Pushed)
- `docs/design/part-b.md`: Design doc.
- `.gitignore` (separate commit): Ignore `ml/data/`, `*.cmw`, `*.onnx`, `*.pt`, `*.zst`.
- `ml/` package + `requirements-ml.txt` + `tests/ml/` + `.github/workflows/ci-ml.yml`:
  - `ml/encoding.py`: 780-dim side-to-move encoder + sparse indices + `canonical_fen_key`, EP only when `has_legal_en_passant()`.
  - `ml/labels.py`: Exact `+/-10000` mate mapping (side-to-move POV), clip `[-1500, 1500]`, `tanh(cp / 400)`, shared `compute_metrics`.
  - `ml/model.py`: `ChessEvalMLP(780->256->32->1)`, `MaterialBaseline`, `LinearBaseline`.
  - `ml/dataset.py`: `.pgn`/`.pgn.zst` reader, game-level split, cross-split FEN dedup, Stockfish labeller.
  - `ml/export.py`: `CMW1` binary export/validator (`832,804` bytes), `write_synthetic_cmw`, `export_onnx`.
  - `ml/train.py`: Reproducible training + honest baseline comparison report on untouched test set.
  - `ml/runtime.py`: Lazy `onnxruntime` loader (no `torch` at API runtime).
- `backend/routers/analysis.py` (separate commit): Experimental `GET /analysis/nn?fen=...` behind `NN_EVAL_ENABLED` (`503` when off/missing, `422` invalid FEN, `120/minute` rate limit).

## Local Test Output (Windows Python 3.14.2)
- `tests/ml/test_encoding.py`: **5 passed**
- `tests/ml/test_leakage.py`: **1 passed**
- `tests/ml/test_model_and_export.py`: **3 passed, 1 failed** (`test_onnx_export_parity` — `onnx` package not installed locally; CI installs `requirements-ml.txt` including `onnx>=1.16`)
- `tests/ml/test_nn_endpoint.py`: **4 passed**
- `tests/phase3/test_auth_coverage.py`: **1 passed** (all 21 protected routes return `401`)

## Next
1. **Part B Testing Team (Team 4) gate completed — Verdict: FAIL.** Report at `docs/tests/part-b.md`.
   - **DEFECT-B1 (MEDIUM/HIGH, gate blocker):** Corrupt/unreadable `.onnx` file raises `onnxruntime.capi.onnxruntime_pybind11_state.InvalidProtobuf` (not a `RuntimeError`/`OSError`), so `GET /analysis/nn` returns HTTP `500` instead of `503` (`ml/runtime.py:26`, `backend/routers/analysis.py:634`).
   - Added edge/hostile tests (`tests/ml/`: 19 passed, 2 failed — `test_onnx_export_parity` missing local `onnx`, `test_nn_endpoint_returns_503_on_corrupt_onnx_file` exposing DEFECT-B1); `tests/phase3/test_auth_coverage.py` passed (1/1); mutation check on `ml/encoding.py:65` killed and restored (`git diff ml/` empty); synthetic `train_and_evaluate` dry-run passed (`cmw_size=832804`, `all_finite=True`).
2. Fix **DEFECT-B1** (wrap ORT load/inference errors in `RuntimeError` inside `ml/runtime.py`), re-run Team 4 gate, push `feat/nn-evaluator` to run `CI ML Evaluator (Part B)` (verifying `onnx` parity).
3. Run the **2,000-position Lichess pilot** (record month + CC0 licence in `ml/data_card.md`) and report untouched test metrics honestly before Part B sign-off.
