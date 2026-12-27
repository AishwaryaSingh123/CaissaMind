# Part C Independent Verification Report (Team 4)

- **Branch / Commit Tested:** `feat/cpp-inference` at `061a21f` (`worktree: C:\Users\aishw\OneDrive\Desktop\caissaminds-wt-part-c`)
- **Base / Contracts:** `c8725c3` — [contracts.md](../design/contracts.md), [part-c.md](../design/part-c.md), [ci-inference.yml](../../.github/workflows/ci-inference.yml)
- **Overall Verdict:** **PASS** *(ONNX Runtime comparison not run locally; GitHub Actions CI for `061a21f` awaiting confirmation)*
- **Production Code Modified:** None (`git diff native/inference/src/` empty after mutation check restore).

---

## 1. Machine & Toolchain Info

```text
Linux MSI 6.18.33.1-microsoft-standard-WSL2 #1 SMP PREEMPT_DYNAMIC Fri Jun  5 01:12:21 UTC 2026 x86_64 GNU/Linux
g++ (Ubuntu 15.2.0-16ubuntu1) 15.2.0
cmake version 4.2.3
Python 3.14.4 (WSL) / torch 2.10.0+cpu, chess 1.11.2, numpy 2.4.2, onnxruntime 1.24.2, pytest 9.1.1 (Windows; onnx missing in both)
CPU(s): 16
Model name: 12th Gen Intel(R) Core(TM) i7-12650H
AVX2 + FMA flags present: avx2, fma
```

---

## 2. Check 1 — Release (`-DCM_OPT_INFO_VEC=ON`) & ASan+UBSan Builds + CTest

Commands (executed in WSL2 Ubuntu, build dirs in `/var/tmp/`):
```bash
cmake -S /mnt/c/Users/aishw/OneDrive/Desktop/caissaminds-wt-part-c/native/inference -B /var/tmp/cm-test-rel -DCMAKE_BUILD_TYPE=Release -DCM_OPT_INFO_VEC=ON
cmake --build /var/tmp/cm-test-rel --parallel
ctest --test-dir /var/tmp/cm-test-rel --output-on-failure -V

cmake -S /mnt/c/Users/aishw/OneDrive/Desktop/caissaminds-wt-part-c/native/inference -B /var/tmp/cm-test-asan -DCMAKE_BUILD_TYPE=Debug -DCM_ENABLE_SANITIZERS=ON
cmake --build /var/tmp/cm-test-asan --parallel
ctest --test-dir /var/tmp/cm-test-asan --output-on-failure -V
```

Results:
- **Release:** Built with **zero warnings**; `100% tests passed, 0 tests failed out of 1` (`0.03 sec`). Output: `ALL test_inference checks passed (has_avx2_fma=true).`
- **ASan + UBSan:** Built with **zero warnings**; `100% tests passed, 0 tests failed out of 1` (`0.14 sec`). Output: `ALL test_inference checks passed (has_avx2_fma=true).`
- **Release compiler flags** (verified in `CMakeFiles/*/flags.make`):
  - `cm_inference_lib`: `-O3 -DNDEBUG -std=c++17 -Wall -Wextra -Wpedantic -fopt-info-vec`
  - `cm_infer`: `-O3 -DNDEBUG -std=c++17 -Wall -Wextra -Wpedantic`
  - `cm_bench`: `-O3 -DNDEBUG -std=c++17 -Wall -Wextra -Wpedantic`
- **GCC `-fopt-info-vec` report** (exact lines from `cm_inference.cpp`):
  - `forward_scalar`: lines `490`, `500`, `507` — `optimized: loop vectorized using 16 byte vectors` (SSE2)
  - `forward_sparse`: lines `521`, `525`, `535`, `542` — `optimized: loop vectorized using 16 byte vectors` (SSE2)
  - `w1_t` transpose: line `330` — `optimized: loop vectorized using 16 byte vectors` (`loop versioned for vectorization because of possible aliasing`)

---

## 3. Check 2 — Edge & Hostile Probes on `cm_infer`

All probes executed against `/var/tmp/cm-test-rel/cm_infer` in WSL2 Ubuntu using dynamically generated synthetic `CMW1` (`832,804` bytes).

| Category | Case | Expected | Actual | Result |
| --- | --- | --- | --- | --- |
| Dense valid | `0.0`/`1.0` array (`len=780`) | `0` | `0` | PASS |
| Dense valid | Rich active indices (`--backend avx2`) | `0` | `0` | PASS |
| Output contract | JSON keys | `["score_norm","backend","elapsed_us"]` | `["score_norm","backend","elapsed_us"]` | PASS |
| Output precision | `score_norm` raw token | `9` sig digits (`%.9g`) | `-0.0131120384` (9 sig digits), `-0.0102255782` (9 sig digits) | PASS |
| Dense hostile | `0.5`, `-1`, `2`, `1.0001`, `01`, `"1"`, `true`, `NaN`, `Infinity`, `-Infinity`, `null`, `false`, `+1`, `00`, `1.` | `2` | `2` (all 15) | PASS |
| Dense note | `-0.0`, `1e0` | `0` (valid JSON == `0`/`1`) | `0` | INFO |
| Dense structure | `[]`, len `779`, len `781`, trailing garbage, trailing comma | `2` | `2` (all 5) | PASS |
| Sparse valid | `{"indices":[]}` | `0` | `0` | PASS |
| Sparse hostile | `-1`, `780`, `[4,4]`, `[1.0]`, `[01]`, extra key, wrong key, trailing garbage, trailing comma, `[true]`, `["1"]`, empty `--features ""`, empty stdin | `2` | `2` (all 13) | PASS |
| Corrupt `.cmw` | `0B`, `16B`, `-4B`, `-1B`, `+1B`, bad magic, bad version, bad `input_size`/`hidden1`/`hidden2`/`output_size`, bad `activation_id` | `2` | `2` (all 12) | PASS |
| Non-finite `.cmw` | `NaN`, `+Inf`, `-Inf` in `W1[0]` and `b3` | `2` | `2` (all 6) | PASS |
| Missing `.cmw` | Non-existent path | `1` | `1` | PASS |
| Invalid flag | `--backend neon` | `2` | `2` | PASS |
| Batch mode | `--batch-stdin` (2 valid lines) | `0` (2 lines) | `0` (2 lines) | PASS |
| Non-zero `reserved` | Header offset `28` set to `1` | *(info)* | `0` (not validated; see §7) | INFO |

---

## 4. Check 3 — Real 1,000-Position Parity (Part B `eval_model.cmw` + `parity_1000.jsonl`)

Read-only inputs from Part B worktree (`ml/data/scaled_50k_d12/`):
- `eval_model.cmw`: `832,804` bytes (no `.pt` checkpoint present in that folder; fresh PyTorch `ContractMLP` loaded from `eval_model.cmw` weights)
- `parity_1000.jsonl`: `1,000` rows (`2` with legal en passant active), FENs encoded strictly per `contracts.md` §1 via `python-chess`.

| Backend (requested / actual) | `max_abs_diff` | `mean_abs_diff` | Checksum (1,000 pos) | `< 1e-5` |
| --- | --- | --- | --- | --- |
| `scalar` / `scalar` | `3.870e-07` | `6.680e-08` | `74.4311004` | **PASS** |
| `sparse` / `sparse` | `3.870e-07` | `6.680e-08` | `74.4311004` | **PASS** |
| `avx2` / `avx2` | `3.573e-07` | `6.899e-08` | `74.4311005` | **PASS** |
| PyTorch reference | — | — | `74.431106` | — |

Dense-array spot check (first 50 real rows):
- `scalar`: `max_abs_diff = 2.757e-07` (`pass_1e-5 = True`)
- `avx2`: `max_abs_diff = 2.235e-07` (`pass_1e-5 = True`)

*(Note: `tests/native/test_inference_parity.py` was not run directly via `pytest` in WSL because `numpy` and `pytest` are not installed in WSL Python 3.14.4; `.github/workflows/ci-inference.yml` installs both on Ubuntu.)*

---

## 5. Check 4 — Inference-Only Benchmark (`cm_bench`) & ONNX Status

Verified `native/inference/src/bench.cpp` lines `109-114`: pre-parses all feature vectors into memory before timing; zero JSON parsing or process startup inside the timed loop (only `cm_infer::forward` + `checksum += static_cast<double>(y)`). All three backends share identical Release compile flags (`-O3 -DNDEBUG -std=c++17 -Wall -Wextra -Wpedantic`).

Command:
```bash
/var/tmp/cm-test-rel/cm_bench --weights /mnt/c/Users/aishw/OneDrive/Desktop/caissaminds-wt-part-b/ml/data/scaled_50k_d12/eval_model.cmw --inputs <inputs_1000.jsonl> --warmup 1 --runs 5
```

Raw output:
```json
{"positions":1000,"runs":5,"warmup":1,"has_avx2_fma":true,"results":[{"requested":"scalar","actual":"scalar","median_us":122.5164,"p95_us":123.1989,"checksum":74.4311004},{"requested":"sparse","actual":"sparse","median_us":5.7651,"p95_us":5.9016,"checksum":74.4311004},{"requested":"avx2","actual":"avx2","median_us":1.2605,"p95_us":1.2947,"checksum":74.4311005}]}
```

| Backend | Median (µs/pos) | p95 (µs/pos) | Speedup vs `scalar` | Checksum |
| --- | --- | --- | --- | --- |
| `scalar` (auto-vec 16-B SSE2) | `122.5164` | `123.1989` | `1.00x` | `74.4311004` |
| `sparse` (auto-vec 16-B SSE2) | `5.7651` | `5.9016` | `21.25x` | `74.4311004` |
| `avx2` (AVX2+FMA, unaligned `loadu`) | `1.2605` | `1.2947` | `97.20x` (`4.57x` vs `sparse`) | `74.4311005` |
| **ONNX Runtime** (`intra_op_num_threads=1`) | **NOT RUN** | **NOT RUN** | — | — |

**ONNX Runtime status:** Pending / NOT RUN locally. `onnx` is not installed in either Windows Python or WSL Python 3.14.4, and `eval_model.onnx` is not present in `ml/data/scaled_50k_d12/` (`onnxruntime 1.24.2` is installed in Windows Python only).

---

## 6. Check 5 — Mutation Check

- **Mutation:** Temporarily changed `forward_sparse` in `native/inference/src/cm_inference.cpp:517` from `h1[j] = m.b1[j];` to `h1[j] = 0.0f;`.
- **Command:** `cmake --build /var/tmp/cm-test-rel --parallel && ctest --test-dir /var/tmp/cm-test-rel --output-on-failure`
- **Mutated Output (exit `1`):**
```text
    Start 1: test_inference
1/1 Test #1: test_inference ...................***Failed    0.01 sec
CHECK failed at /mnt/c/Users/aishw/OneDrive/Desktop/caissaminds-wt-part-c/native/inference/tests/test_inference.cpp:108: std::fabs(y_scalar - y_sparse) < 1e-6f

0% tests passed, 1 tests failed out of 1
```
- **Restore:** Reverted line 517 back to `h1[j] = m.b1[j];` via exact file edit (no `git checkout`/`git restore`). Verified `git diff native/inference/src/` is empty.
- **Re-run Output (exit `0`):**
```text
1/1 Test #1: test_inference ...................   Passed    0.02 sec

100% tests passed, 0 tests failed out of 1
```

---

## 7. Check 6 — Tracked Files Audit & Check 7 — CI Status

- **`git ls-files` audit:** `207` tracked files; **0** files `> 100 KB`; **0** files matching `*.cmw`, `*.onnx`, `*.pt`, `*.pth`, `*.zst`, `*.bin`, `*.parquet`, `*.csv`, `*.jsonl`, or `*.pcap`.
- **Secret grep** across Part C paths (`native/inference`, `tests/native/test_inference_parity.py`, `.github/workflows/ci-inference.yml`, `docs/design/part-c.md`): **0** matches.
- **Part C commit diff (`c8725c3..061a21f`):** Touched only Part C-owned paths (`.github/workflows/ci-inference.yml`, `docs/design/handoff.md`, `docs/design/part-c.md`, `native/inference/**`, `tests/native/test_inference_parity.py`).
- **GitHub Actions CI for `061a21f`:** **Awaiting confirmation** (not provided in prompt).

---

## 8. Open Defects & Observations (Severity-Rated)

| Severity | Location | Finding | Impact / Recommendation |
| --- | --- | --- | --- |
| **Low-Medium** (Hardening) | `cm_inference.cpp:258-264` | `load_cmw` allocates `std::vector<uint8_t> raw(file_size)` **before** verifying `file_size == kExpectedFileSize` (line `292`). | Crafted multi-GB `.cmw` can cause huge heap allocation before rejection. Move size equality check before allocation in a follow-up hardening PR. |
| **Low** (Spec nit) | `cm_inference.cpp:274-291` | Header `reserved` field (offset `28`) is not verified to be `0`. | Non-zero `reserved` exits `0`. Not explicitly required by `contracts.md` §2 rejection list, but worth tightening. |
| **Low** (Ergonomics) | `bench.cpp:40,42` | `std::stoi` on `--runs` / `--warmup` is unguarded; non-numeric input throws an uncaught exception. | Benchmark CLI only; not a contract violation. |
| **Info** | `docs/design/handoff.md` | `-fopt-info-vec` note cited only `forward_scalar` lines `490,500,507`, omitting `forward_sparse` (`521,525,535,542`) and `w1_t` transpose (`330`). | Fixed in `handoff.md` in this commit. |
| **Info** | `cm_inference.cpp:97-101` | Dense JSON parser accepts `-0.0` and `1e0` as valid `0`/`1` (exit `0`). | Valid JSON numbers numerically equal to `0`/`1`; documented for transparency. |
