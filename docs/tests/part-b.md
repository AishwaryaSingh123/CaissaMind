# Part B Test Report — Independent Testing Team (Team 4)

- **Gate Verdict:** **FAIL** (blocked on **DEFECT-B1**: corrupt/unreadable `.onnx` returns HTTP `500` instead of `503`; plus pending `onnx` export parity CI run & 2,000-position Lichess pilot / `ml/data_card.md`)
- **Branch:** `feat/nn-evaluator` (local, not pushed)
- **Commits Tested:** `62c50d2`, `62a867f`, `bc656d9` (`base: merge/integration c8725c3`)
- **Worktree:** `C:\Users\aishw\OneDrive\Desktop\caissaminds-wt-part-b`
- **Date:** 2026-12-28
- **Files Modified by Testing Team:** Additive tests only (`tests/ml/test_encoding.py`, `tests/ml/test_leakage.py`, `tests/ml/test_model_and_export.py`, `tests/ml/test_nn_endpoint.py`), `docs/tests/part-b.md`, `docs/design/handoff.md`. Zero edits to `ml/` or `backend/` (mutation check restored cleanly).

---

## 1. Environment & Toolchain

- **OS:** Windows 10 Home Single Language `26H2` (build `26300`)
- **Python / pytest:** `Python 3.14.2`, `pytest 9.1.1`
- **Installed ML packages:** `numpy 2.4.2`, `scipy 1.17.1`, `sklearn 1.8.0`, `chess 1.11.2`, `zstandard 0.25.0`, `torch 2.10.0+cpu`, `onnxruntime 1.24.2`
- **Missing ML package:** **`onnx: MISSING`** (`test_onnx_export_parity` could not be verified locally)

---

## 2. Requirements vs Contract Audit (`contracts.md` & `part-b.md`)

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | `INPUT_SIZE = 780` (768 piece-square + 4 castling + 8 EP one-hot only when `board.has_legal_en_passant()` is `True`), side-to-move POV, sparse == dense | **PASS** | `ml/encoding.py:8-78`; verified start pos (`36`), all 16 castling subsets + Black swap, pinned EP excluded, Black legal EP mirror identity, checkmate/stalemate/promotion sparse match (`<= 37` active indices), invalid FEN raises `ValueError` |
| 2 | Labels: mate -> exact `+/-10000 cp` (STM POV), clip `[-1500, 1500]`, `y = tanh(cp / 400.0)` | **PASS** | `ml/labels.py:13-39`; checked `score_to_cp_stm`, `cp_to_target`, `target_to_cp_approx` |
| 3 | Baselines (`MaterialBaseline`, `LinearBaseline`) and `ChessEvalMLP` share exact same `y`, split, and metrics (`mae`, `rmse`, `sign_accuracy`, `spearman`) | **PASS (with DEFECT-B2)** | `ml/train.py:45-93`; dry-run confirmed all metrics finite and exact `832,804`-byte `.cmw` |
| 4 | Leakage prevention: game-level split BEFORE extraction + cross-split normalized FEN dedup | **PASS** | `ml/dataset.py:47-104`, `ml/encoding.py:81-84`; verified shared openings, transpositions, duplicate games, castling preserved, illegal EP collapsed to `-` |
| 5 | `CMW1` export/loader: 32-byte header, dims `780/256/32/1`, `act=1`, `reserved=0`, row-major `<f4`, exact `832,804` bytes, rejects corrupt/NaN/Inf | **PASS** | `ml/export.py:15-106`; verified roundtrip + bad magic, bad version, bad dim, bad activation, `< 32` B header, truncated, `+1` trailing byte, `NaN`, `+Inf`, `-Inf` |
| 6 | ONNX opset 17 parity with PyTorch (`max diff < 1e-5`) | **NOT RUN (missing `onnx`)** | `onnx` is not installed locally; `test_onnx_export_parity` fails cleanly until run in CI with `requirements-ml.txt` |
| 7 | `GET /analysis/nn`: default off -> `503`, missing model -> `503`, invalid/oversized FEN -> `422`, `@limiter.limit("120/minute")`, lazy import | **PASS (except corrupt model)** | `backend/routers/analysis.py:605-635`; `503` off/missing, `422` invalid & 500-char FEN, `200` mocked contract payload |
| 8 | Corrupt/unreadable ONNX model -> HTTP `503` (never `500`) | **FAIL** | **DEFECT-B1:** `onnxruntime` C++ exceptions (`InvalidProtobuf`, `Fail`, `NoSuchFile`, `RuntimeException`, `InvalidArgument`) inherit directly from `Exception`, NOT `RuntimeError`/`OSError`, bypassing `analysis.py:634` and returning HTTP **`500`** |
| 9 | Auth regression (`tests/phase3/test_auth_coverage.py`) | **PASS** | `1 passed in 0.22s` |
| 10 | `.gitignore` & hygiene (no datasets, `.pgn/.zst/.cmw/.onnx/.pt/.parquet/.bin`, secrets, or files > 100 KB tracked) | **PASS** | `.gitignore:50-55`; `git ls-files` returned 0 large/forbidden files; secret scan returned 0 hits |
| 11 | 2,000-position Lichess pilot + `ml/data_card.md` (month + CC0 1.0 licence + untouched test metrics) | **PENDING** | `ml/data_card.md` does not exist yet (`part-b.md:14-15`) |

---

## 3. Exact Commands & Real Output

### 3.1 Full `tests/ml/` + Auth Regression (after adding edge/hostile tests)
```powershell
pytest tests/ml/ -v --tb=short
# FAILED tests/ml/test_model_and_export.py::test_onnx_export_parity - `onnx` package is missing
# FAILED tests/ml/test_nn_endpoint.py::test_nn_endpoint_returns_503_on_corrupt_onnx_file - assert 500 == 503
# 2 failed, 19 passed, 32 warnings in 8.72s

pytest tests/phase3/test_auth_coverage.py -v --tb=short
# 1 passed, 22 warnings in 0.22s
```

### 3.2 `onnxruntime` Exception Inheritance Check
```text
InvalidProtobuf ['InvalidProtobuf', 'Exception', 'BaseException', 'object']
Fail ['Fail', 'Exception', 'BaseException', 'object']
NoSuchFile ['NoSuchFile', 'Exception', 'BaseException', 'object']
RuntimeException ['RuntimeException', 'Exception', 'BaseException', 'object']
InvalidArgument ['InvalidArgument', 'Exception', 'BaseException', 'object']
```

### 3.3 Mutation Check (`ml/encoding.py:65`)
- **Mutation:** Removed `and board.has_legal_en_passant()` from `ml/encoding.py:65`.
- **Mutated run:** `pytest tests/ml/test_encoding.py -v --tb=short`
  ```text
  FAILED tests/ml/test_encoding.py::test_en_passant_only_when_legal_capture_exists
  FAILED tests/ml/test_encoding.py::test_pinned_en_passant_not_encoded
  2 failed, 6 passed, 1 warning in 1.48s
  ```
- **Restore verification:** Exact original line restored; `git diff ml/` empty; re-run:
  ```text
  8 passed, 1 warning in 1.52s
  ```

### 3.4 Synthetic `ml/train.py` Dry-Run
```text
DRY_RUN: {'train': 6, 'val': 2, 'test': 2} cmw_size= 832804 exact= True all_finite= True
```

### 3.5 GitHub Actions CI Status
- Branch `feat/nn-evaluator` is **local only (not pushed)**, so `.github/workflows/ci-ml.yml` has **not** run yet.

---

## 4. Open Defects & Pending Requirements

| ID | Severity | Location | Description |
|---|---|---|---|
| **DEFECT-B1** | **MEDIUM/HIGH** (Gate Blocker) | `backend/routers/analysis.py:634`, `ml/runtime.py:26` | Corrupt/unreadable `.onnx` file raises `onnxruntime.capi.onnxruntime_pybind11_state.InvalidProtobuf` (inherits directly from `Exception`, not `RuntimeError`/`OSError`), returning HTTP `500` instead of `503`. Fix: catch ORT exceptions inside `ml/runtime.py:_get_session()` and re-raise `RuntimeError`. |
| **DEFECT-B2** | **LOW** | `ml/labels.py:59-61` | Comment says `exact 0.0 matched by abs(pred) < 0.05 or sign equality` on non-zero targets, but code runs exact `np.sign(yp) == np.sign(yt)` on all targets. |
| **DEFECT-B3** | **LOW** | `ml/labels.py:44`, `ml/runtime.py:41-48` | `target_to_cp_approx(float("nan"))` evaluates `max(-0.9999, min(0.9999, nan))` = `+0.9999` (`+3686 cp`), silently hiding non-finite model output. |
| **DEFECT-B4** | **INFO** | `ml/export.py:73` | `load_cmw` unpacks `_reserved` without asserting `reserved == 0`. |
| **DEFECT-B5** | **INFO** | `ml/dataset.py:19-44` | `iter_pgn_games` assigns sequential integer `game_id` ignoring PGN headers (safe against position leakage due to global `seen_keys` dedup). |
| **PENDING-1** | **GATE** | `tests/ml/test_model_and_export.py:106` | `onnx` package missing locally; run `CI ML Evaluator (Part B)` on GitHub Actions to verify opset 17 ONNX <-> PyTorch parity. |
| **PENDING-2** | **GATE** | `ml/data_card.md` | 2,000-position Lichess pilot (with month, CC0 1.0 licence, and untouched test metrics vs both baselines) has not been run yet. |
