# CaissaMinds Handoff Log

- **Branch:** `feat/cpp-inference` (worktree: `C:\Users\aishw\OneDrive\Desktop\caissaminds-wt-part-c`)
- **Base:** `merge/integration` (`c8725c3`)
- **Parallel branches:**
  - `feat/cpp-replay-detector` (`e63c387`, pushed, CI PASS, Team 4 recheck PASS)
  - `feat/nn-evaluator` (`4411607`, pushed, **CI PASS** run `52175722896`; 50k `depth=12` `eval_model.cmw` + `parity_1000.jsonl` ready locally in Part B `ml/data/scaled_50k_d12/`)
- **Workspace checkout:** `remake` (`e134efa`) — left untouched with 9 untracked paths and uncommitted `master-parallel.md`

## Done (Part C — Pushed at `061a21f`, Team 4 Gate PASS)
- Updated `docs/design/part-c.md` with all 4 approved revisions (strict binary `0`/`1` dense check + contract compatibility check, `b1` init for `sparse`/`avx2`, unaligned `loadu` with no 32-byte alignment claim, inference-only `cm_bench` + `-fopt-info-vec` note + 9 significant digits).
- Implemented `native/inference/`:
  - `CMakeLists.txt`, `include/cm_inference.hpp`, `src/cm_inference.cpp`, `src/main.cpp`, `src/bench.cpp`, `tests/test_inference.cpp`.
- Added `tests/native/test_inference_parity.py` and `.github/workflows/ci-inference.yml`.
- **Team 4 independent verification (`docs/tests/part-c.md`):** **PASS** (no production code modified; `git diff native/inference/src/` empty).
  - Release (`-DCM_OPT_INFO_VEC=ON`) + ASan+UBSan builds/ctest passed (`0.03s` / `0.14s`, zero warnings). GCC 15.2.0 auto-vectorized **16-byte SSE2** loops in `forward_scalar` (`490,500,507`), `forward_sparse` (`521,525,535,542`), and `w1_t` transpose (`330`).
  - Hostile CLI probes passed (all required dense/sparse/corrupt `.cmw`/NaN/Inf cases exit `2`, valid dense `0.0`/`1.0` & sparse `{"indices":[]}` exit `0`, missing `.cmw` exits `1`, `contracts.md` §5 keys exact, `score_norm` `%.9g`).
  - Real 1,000-position parity vs Part B `eval_model.cmw` + `parity_1000.jsonl`: `scalar` `3.870e-07`, `sparse` `3.870e-07`, `avx2` `3.573e-07` (`pass_1e-5 = True`).
  - `cm_bench` (`warmup=1`, `runs=5`, inference-only): `scalar` `122.5164 us/pos` (p95 `123.1989`), `sparse` `5.7651 us/pos` (p95 `5.9016`, `21.25x`), `avx2` `1.2605 us/pos` (p95 `1.2947`, `97.20x` vs scalar / `4.57x` vs sparse).
  - Mutation check (`forward_sparse` omitting `b1` init) failed `test_inference.cpp:108`, restored, re-passed (`0.02s`).
  - `git ls-files` clean (207 files, none > 100 KB, no weights/datasets/secrets).
  - **Pending:** ONNX Runtime benchmark (not run locally — `onnx` missing, no `eval_model.onnx`); GitHub Actions CI status for `061a21f` (awaiting confirmation).
  - **Minor non-blocking notes:** `load_cmw` allocates `raw(file_size)` before checking exact `kExpectedFileSize` (Low-Medium hardening); `reserved` field not checked `== 0` (Low).

## Verified Local Results (WSL2 Ubuntu, Linux 6.18.33.1, GCC 15.2.0, 12th Gen Intel i7-12650H)
- **Release build + ctest (`-DCM_OPT_INFO_VEC=ON`):** `100% tests passed` (`0.02s`, zero warnings). GCC auto-vectorized **16-byte (SSE2)** loops in `forward_scalar` (`cm_inference.cpp:490,500,507`), `forward_sparse` (`521,525,535,542`), and `w1_t` transpose (`330`).
- **ASan + UBSan build + ctest:** `100% tests passed` (`0.15s`, zero warnings/errors).
- **Real 1,000-position parity (Part B 50k `depth=12` `eval_model.cmw` vs PyTorch):**
  - `scalar`: `max_abs_diff = 3.870e-07`, `mean_abs_diff = 6.680e-08` (`pass_1e-5 = True`)
  - `sparse`: `max_abs_diff = 3.870e-07`, `mean_abs_diff = 6.680e-08` (`pass_1e-5 = True`)
  - `avx2`:   `max_abs_diff = 3.573e-07`, `mean_abs_diff = 6.899e-08` (`pass_1e-5 = True`)
- **Inference-only benchmark (`cm_bench`, warm-up=1, runs=5, 1,000 positions, no JSON/spawn, identical Release flags):**
  - `scalar` (auto-vectorized 16-B SSE2): median **`124.2695 us/pos`**, p95 `133.5574 us/pos`, checksum `74.4311004`
  - `sparse` (starts from `b1`, contiguous `W1_T`): median **`5.5360 us/pos`**, p95 `5.6365 us/pos` (**22.4x** vs scalar), checksum `74.4311004`
  - `avx2` (AVX2+FMA, unaligned `loadu`): median **`1.1423 us/pos`**, p95 `1.3135 us/pos` (**108.8x** vs scalar, **4.8x** vs sparse), checksum `74.4311005`
- **ONNX Runtime benchmark:** **NOT RUN** locally (`onnx` package not installed in Windows Python 3.14.2 to export `.onnx`).
- **Python synthetic parity + hostile CLI checks (via WSL `stdin`):** `ALL_PYTHON_PARITY_AND_CLI_CHECKS_PASSED` (sample: `{"score_norm":0.0276917554,"backend":"avx2","elapsed_us":7.094}`).

## Next
1. Confirm GitHub Actions CI run for `061a21f` (`CI C++ Inference (Part C)`), and optionally push Team 4's `docs/tests/part-c.md` + `docs/design/handoff.md` commit when approved.
2. Optionally run ONNX Runtime comparison once `onnx` is installed and `eval_model.onnx` is exported.
3. Merge PRs into `merge/integration` strictly in order **A → B → C** with fresh-clone tests after each merge.
