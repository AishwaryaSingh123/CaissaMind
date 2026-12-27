# CaissaMinds Handoff Log

- **Branch:** `feat/nn-evaluator` (worktree: `C:\Users\aishw\OneDrive\Desktop\caissaminds-wt-part-b`)
- **Base:** `merge/integration` (`c8725c3`)
- **Parallel branch:** `feat/cpp-replay-detector` (`e63c387`, Team 4 recheck PASS on `a9a264c`; awaiting user push approval)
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

## Local Test Output (Windows Python 3.14.2 — after DEFECT-B1/B2/B3 fixes)
- `python -m pytest tests/ml/ tests/phase3/test_auth_coverage.py -v --tb=short`: **21 passed, 1 failed** (only `test_onnx_export_parity` — `onnx` package not installed locally; CI installs `requirements-ml.txt` including `onnx>=1.16`).
- `test_nn_endpoint_returns_503_on_corrupt_onnx_file`: **PASSED** (DEFECT-B1 fixed).
- `target_to_cp_approx(nan/inf/-inf)`: all raise `ValueError` (DEFECT-B3 fixed).

## Next
1. **Part B DEFECT-B1, DEFECT-B2, DEFECT-B3 fixed locally** (original Team 4 report in `docs/tests/part-b.md` remains FAIL until recheck + pending items complete):
   - **DEFECT-B1:** `ml/runtime.py` now wraps ORT session load/run failures in `RuntimeError`, resets cached session on load failure, and rejects non-finite outputs.
   - **DEFECT-B2:** Updated misleading `sign_accuracy` comment in `ml/labels.py` to match exact `np.sign` equality.
   - **DEFECT-B3:** `ml/labels.py:target_to_cp_approx()` now raises `ValueError` on `NaN`/`Inf`.
   - `DEFECT-B4` (`_reserved` header field) and `DEFECT-B5` (sequential `game_id`) left unchanged (LOW/INFO).
2. **CI status:**
   - `feat/cpp-replay-detector` (`e63c387`): **PASS**.
   - `feat/nn-evaluator` (`09de557`): **20 passed, 1 failed** — `test_onnx_export_parity` failed with `ModuleNotFoundError: No module named 'onnxscript'` (PyTorch 2.9+/2.10+ defaults `torch.onnx.export` to `dynamo=True`).
   - **Fixed locally (not pushed):** Added `onnxscript>=0.1` to `requirements-ml.txt` and passed `dynamo=False` in `ml/export.py:export_onnx` (when supported by `torch.onnx.export`'s signature) to preserve `dynamic_axes` and single-file opset-17 export.
   - Local `pytest tests/ml/ -v --tb=short` (Windows Python 3.14.2): `20 passed, 1 failed` (`onnx` is not installed locally; CI installs `requirements-ml.txt`).
3. **Architecture locked:** Keeping `780 -> 256 -> 32 -> 1` (`contracts.md` unchanged, `CMW1` `832,804` bytes).
3. **2k pilot + 50k `depth=12` scaled run completed** (see tracked `ml/data_card.md`; datasets & `.cmw` stay gitignored under `ml/data/`):
   - **2k pilot (`depth=8`):** `train=1636/val=196/test=168`, `best_val_mse=0.304634`, MLP trailed Material on MAE/RMSE/Spearman.
   - **50k scaled (`depth=12`, 6 workers, `252.8s`, `197.8 pos/s`):** `8,451` games, `train=40032/val=5027/test=4941`, `zero_leakage=True`, `best_val_mse=0.173762` (ep 6).
   - Untouched test (`n=4,941`, `y ∈ [-1, 1]`): Material `0.318/0.452/0.519/0.750`; Linear `0.355/0.459/0.781/0.757`; **MLP `0.294/0.424/0.787/0.776`** (beats both baselines on all 4 metrics!).
   - Saved `ml/data/scaled_50k_d12/eval_model.cmw` (`832,804` B) and `parity_1000.jsonl` for Part C.
   - Added `!ml/data_card.md` to `.gitignore`.
4. **Next:** Fix Part B CI failure once user pastes the log, then Part B Team 4 recheck and start Part C (`feat/cpp-inference`).
