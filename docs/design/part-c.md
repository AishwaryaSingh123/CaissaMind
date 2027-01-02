# Part C Design — C++17 Chess MLP Inference (`native/inference/`)

Branch: `feat/cpp-inference`
Status: **APPROVED WITH REVISIONS** (waiting for Part B CI confirmation before coding)
Owner folder: `native/inference/` (tests: `tests/native/test_inference_*.py`, CI: `.github/workflows/ci-inference.yml`, docs: `docs/design/part-c.md`, `docs/tests/part-c.md`)
Shared contract: [contracts.md](./contracts.md)

---

## 1. Goal & Scope
Implement a small, readable, interview-explainable C++17 inference engine for Part B's `780 -> 256 -> 32 -> 1` (`ReLU`, `ReLU`, `tanh`) `CMW1` model, progressing through three backends:
1. **`scalar`**: Reference dense matrix-vector multiply over row-major `W1 (256x780)`, `W2 (32x256)`, `W3 (1x32)`. Compiled with the **same optimization flags** as the other backends (we record compiler auto-vectorization output via `-fopt-info-vec` so any auto-vectorization of `scalar` is reported honestly).
2. **`sparse`**: Transposes `W1` once at load time into contiguous `W1_T (780x256)` (`std::vector<float>`). Initializes `h1[0..255]` from **bias `b1[0..255]`**, then accumulates only the `<= 37` active binary feature indices (`h1[j] += W1_T[idx * 256 + j]`), followed by `ReLU`, `W2*h1 + b2`, `ReLU`, `W3*h2 + b3`, `tanh`.
3. **`avx2`**: AVX2 + FMA vectorized kernels (`__m256`, 8 floats/step) using **unaligned loads/stores** (`_mm256_loadu_ps` / `_mm256_storeu_ps` — no 32-byte alignment assumption on `std::vector<float>`). Initializes `h1[0..255]` from **bias `b1[0..255]`**, then accumulates only the active `W1_T` rows, followed by `ReLU`, `W2`, `ReLU`, `W3`, `tanh`. Guarded by **runtime CPUID detection** (`__builtin_cpu_supports("avx2") && __builtin_cpu_supports("fma")` on x86_64 GCC/Clang) with automatic fallback to `sparse`.

**In scope:**
- Strict `CMW1` binary loader (`32`-byte little-endian header, exact `832,804` bytes for `780 -> 256 -> 32 -> 1`). Rejects wrong magic, unsupported version, mismatched dimensions, unsupported `activation_id`, truncated files, trailing garbage bytes, and `NaN`/`Inf` weights.
- All three backends (`scalar`, `sparse`, `avx2`) selectable via `--backend auto|scalar|sparse|avx2`.
- CLI tool `cm_infer` implementing `contracts.md` §5 (`--weights <path> --features <json|stdin>`), plus optional additive flags `--backend`, `--batch-stdin`, and sparse-index JSON input (`{"indices":[...]}`).
- Separate inference-only benchmark binary `cm_bench` (pre-loads weights and all `1,000` feature vectors into memory **before** timing — zero JSON parsing or process startup inside the timed loop; warm-up + **5 runs**, reporting median and p95 per-position latency in µs).
- Unit tests (`native/inference/tests/test_inference.cpp`) built with **ASan + UBSan** in CMake/CTest.
- Parity test against Part B's **real** 50k `depth=12` `eval_model.cmw` (`832,804` B) on **`1,000` untouched test positions** (`ml/data/scaled_50k_d12/parity_1000.jsonl`), asserting `max |cpp - pytorch| < 1e-5` (float32).
- Honest comparison against single-thread **ONNX Runtime** (`intra_op_num_threads=1`, warm-up, 5 runs, median & p95). Report slower results too!
- Do **not** replace the FastAPI `/analysis/nn` path without a measured reason.

**Out of scope:**
- Committing `.cmw` or `.onnx` files (generate synthetic `CMW1` files dynamically in tests; point parity/bench scripts to local gitignored `ml/data/`).
- Live socket server, INT8 quantization, NNUE incremental updates, GPU/CUDA, multithreaded batching.
- Modifying `backend/` or `contracts.md`.

---

## 2. File Layout (`native/inference/`)
```text
native/inference/
├── CMakeLists.txt
├── include/
│   └── cm_inference.hpp        # CMW1 constants, Model struct, Backend enum, load/infer/cpuid API
├── src/
│   ├── cm_inference.cpp        # Strict CMW1 loader, W1_T build, scalar/sparse/avx2 kernels
│   ├── main.cpp                # CLI: --weights, --features, --backend, --batch-stdin
│   └── bench.cpp               # Inference-only benchmark (no JSON parsing / process spawn)
└── tests/
    └── test_inference.cpp      # C++ tests: header/size/NaN, binary 0/1 check, backend parity
tests/native/
└── test_inference_parity.py    # Synthetic CMW1 parity + hostile CLI tests (+ real 1k parity script)
.github/workflows/
└── ci-inference.yml            # Ubuntu: Release + ASan/UBSan, ctest, pytest parity
```

---

## 3. CLI & Contract Compatibility Check
Single-position invocation matches [contracts.md](./contracts.md) §5:
```bash
cm_infer --weights <path.cmw> --features <json_array|stdin|-> [--backend auto|scalar|sparse|avx2]
```
- **Contract check (no conflict with `contracts.md`):**
  - Required flags `--weights <path>` and `--features <json|stdin>` and output keys `score_norm`, `backend`, `elapsed_us` and exit codes `0/1/2` match `contracts.md` §5 verbatim.
  - Additive optional extensions (`--backend`, `--batch-stdin`, and sparse-index object `{"indices":[12, ...]}`) do not alter the default contract invocation or output schema.
- **Strict input validation (exit `2` on violation):**
  - **Dense JSON array (`[...]`):** length must be exactly `780`; **every element must be strictly `0` or `1` (or `0.0` / `1.0`)**. Any other value (e.g. `0.5`, `-1`, `2`, `NaN`, `Inf`, string, boolean) is rejected with exit `2`.
  - **Sparse JSON object (`{"indices":[...]}`):** every index must be an integer in `[0, 779]`, unique (duplicates rejected with exit `2` to avoid double-adding a binary feature), no extra unknown keys or trailing garbage.
- **Output (stdout, single JSON line, `score_norm` printed with 9 significant digits `%.9g`):**
```json
{"score_norm":0.123456789,"backend":"avx2","elapsed_us":4.2}
```
- Exit codes: `0` success, `1` runtime/I/O error, `2` invalid/corrupt weight file, unknown flag/backend, or bad input.

---

## 4. Risks & Mitigations
| Risk | Mitigation |
| --- | --- |
| AVX2 crashes on non-AVX2 CPUs / non-x86 CI | Use `__attribute__((target("avx2,fma")))` on the AVX2 kernel functions only (never `-mavx2` globally for the binary). Guard dispatch with runtime CPUID check and fall back to `sparse`. |
| Unaligned SIMD load/store UB | Use `_mm256_loadu_ps` / `_mm256_storeu_ps` everywhere on `std::vector<float>` (no 32-byte alignment claim or assumption). |
| Compiler auto-vectorizes `scalar` | Compile all C++ backends in the exact same Release build flags (`-O3`) and record GCC `-fopt-info-vec` output so any auto-vectorization of `scalar` is explicitly reported. |
| Subtle float32 drift (`tanh` / reduction order) | Tolerance upfront: `max_abs_diff < 1e-5` across `scalar`, `sparse`, `avx2`, PyTorch, and ONNX Runtime on `1,000` real positions; print `score_norm` with 9 significant digits. |
| Corrupt / oversized weight file | Reject file size `!= 832,804`, check magic/version/dims/activation, scan every float with `std::isfinite`. |
| Large files or weights committed | Zero `.cmw`/`.onnx` files committed; tests generate temporary `.cmw` dynamically. |

---

## 5. Verification Plan (for Testing Team Gate)
1. **Unit tests (C++ ASan + UBSan):**
   - Synthetic `CMW1` valid load + exact `scalar == sparse == avx2` parity (`max_abs_diff < 1e-6`).
   - Reject: truncated header, truncated payload, `+1` trailing byte, bad magic, bad version, bad `input_size`/`hidden1`/`hidden2`/`output_size`, bad `activation_id`, `NaN`, `+Inf`, `-Inf`.
   - Reject invalid dense inputs: wrong length, `0.5`, `-1`, `2`, `NaN`, `Inf`, malformed JSON.
   - Reject invalid sparse inputs: out-of-range index (`-1`, `780`), duplicate index, float index, malformed JSON.
   - Verify forced `--backend scalar`, `--backend sparse`, `--backend avx2` (or clean fallback on non-AVX2).
2. **Real Part B Parity (1,000 positions):**
   - Using local Part B `ml/data/scaled_50k_d12/eval_model.cmw` and `parity_1000.jsonl`: compare PyTorch `ChessEvalMLP` vs `cm_infer` (`scalar`, `sparse`, `avx2`) across all `1,000` positions; record max/mean abs diff.
3. **Inference-only Benchmark (warm-up, 5 runs, median & p95):**
   - `cm_bench` runs pre-parsed in-memory `1,000` positions (no JSON parsing or process startup) with identical Release compiler flags for `scalar`, `sparse`, and `avx2`, compared against single-thread `onnxruntime` (`intra_op_num_threads=1`). Report `-fopt-info-vec` note for `scalar`.
4. **Mutation check (Testing Team):**
   - Omit adding bias `b1` (or flip an index offset) in `sparse` accumulation and confirm tests fail, then restore.
5. **CI (`.github/workflows/ci-inference.yml`):**
   - Release + ASan/UBSan builds, `ctest`, and Python parity tests on Ubuntu x86_64.
