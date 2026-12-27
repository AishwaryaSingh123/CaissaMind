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
1. Wait for user approval to push `feat/nn-evaluator` (runs `CI ML Evaluator (Part B)` including `onnx` export parity) and/or push `feat/cpp-replay-detector` (`a9a264c`).
2. Run the **2,000-position Lichess pilot** (record month + CC0 licence in `ml/data_card.md`) and report untouched test metrics honestly.
3. Fresh chat for **Part B Testing Team gate** (`docs/tests/part-b.md`).
