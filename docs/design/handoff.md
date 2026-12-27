# CaissaMinds Handoff Log

- **Branch:** `feat/cpp-inference` (worktree: `C:\Users\aishw\OneDrive\Desktop\caissaminds-wt-part-c`)
- **Base:** `merge/integration` (`c8725c3`)
- **Parallel branches:**
  - `feat/cpp-replay-detector` (`e63c387`, pushed, CI PASS, Team 4 recheck PASS)
  - `feat/nn-evaluator` (`4411607`, pushed, **CI PASS** run `52175722896`; 50k `depth=12` `eval_model.cmw` + `parity_1000.jsonl` ready locally in Part B `ml/data/scaled_50k_d12/`)
- **Workspace checkout:** `remake` (`e134efa`) — left untouched with 9 untracked paths and uncommitted `master-parallel.md`

## Done (Part C — Local Commit, Not Pushed)
- Updated `docs/design/part-c.md` with all 4 approved revisions (strict binary `0`/`1` dense check + contract compatibility check, `b1` init for `sparse`/`avx2`, unaligned `loadu` with no 32-byte alignment claim, inference-only `cm_bench` + `-fopt-info-vec` note + 9 significant digits).
- Implemented `native/inference/`:
  - `CMakeLists.txt`, `include/cm_inference.hpp`, `src/cm_inference.cpp`, `src/main.cpp`, `src/bench.cpp`, `tests/test_inference.cpp`.
- Added `tests/native/test_inference_parity.py` and `.github/workflows/ci-inference.yml`.

## Verified Local Results (WSL2 Ubuntu, Linux 6.18.33.1, GCC 15.2.0, 12th Gen Intel i7-12650H)
- **Release build + ctest (`-DCM_OPT_INFO_VEC=ON`):** `100% tests passed` (`0.02s`, zero warnings). GCC auto-vectorized `forward_scalar` loops with **16-byte (SSE2) vectors** (`cm_inference.cpp:490,500,507`).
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
1. Wait for user approval to push `feat/cpp-inference` (triggers `CI C++ Inference (Part C)`).
2. Fresh chat for **Part C Testing Team gate** (`docs/tests/part-c.md`, mutation check).
3. Merge PRs into `merge/integration` strictly in order **A → B → C** with fresh-clone tests after each merge.
