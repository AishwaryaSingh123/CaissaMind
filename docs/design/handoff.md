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
2. **Pushed both branches to `origin`:**
   - `feat/nn-evaluator`: `62c50d2`..`09de557` (triggers `CI ML Evaluator (Part B)` for `test_onnx_export_parity`).
   - `feat/cpp-replay-detector`: `1393c42`..`e63c387` (triggers Part A CI on verified Team 4 PASS fixes).
3. **2,000-position Lichess pilot completed** (see `ml/data_card.md`; dataset & `.cmw` stay gitignored under `ml/data/`):
   - Archive: `lichess_db_standard_rated_2013-01.pgn.zst` (CC0 1.0, `17,761,302` B, SHA-256 `aa40b367...1635`).
   - Stockfish `depth=8`: `10.11 s` (**`197.89 pos/s`**), `254` games, `train=1636 / val=196 / test=168`, `zero_leakage=True`.
   - Test metrics (`y ∈ [-1, 1]`): Material `MAE=0.333 / RMSE=0.461 / sign=0.548 / rho=0.789`; Linear `MAE=0.449 / RMSE=0.583 / sign=0.756 / rho=0.615`; MLP `MAE=0.413 / RMSE=0.590 / sign=0.798 / rho=0.627`.
   - Exported `ml/data/pilot_2k/eval_model.cmw`: exact `832,804` bytes.
4. **Next:** Verify GitHub Actions CI status for both pushed branches, decide whether to scale past the 2k pilot (e.g. 50k positions) or proceed with final Part B Team 4 recheck (`docs/tests/part-b.md`) and Part C (`feat/cpp-inference`).
