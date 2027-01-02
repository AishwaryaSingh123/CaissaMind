# Wave 7 Design Note — In-Process C++17 `CMW1` Binding & Same-CPU ORT Benchmark

- **Branch:** `wave7/cpp-inprocess-ml-v2` (from `origin/main` `2bb2138`)
- **Goal:** Eliminate CLI subprocess spawn and JSON parsing overhead from Part C by exposing `cm_inference_lib` as a **C-ABI shared library (`libcm_inference.so`)**, loading it in-process from Python via `ctypes` behind `NN_BACKEND=cpp`, and adding a reproducible **same-CPU** benchmark comparing single-thread **ONNX Runtime** vs in-process **`scalar` / `sparse` / `avx2`**.

## Components

1. **C-ABI Shared Library (`native/inference/include/cm_c_api.h`, `src/c_api.cpp`)**
   - `cm_model_load(path, err_buf, err_buf_len)` → opaque handle (`nullptr` on error)
   - `cm_model_free(handle)`
   - `cm_model_eval_sparse(handle, indices, count, backend, out_score)` (zero JSON, bounds-checks `idx < 780`, duplicate-safe, returns `0` ok / `-1` invalid input)
   - `cm_model_has_avx2_fma()` & `cm_model_resolve_backend(requested)`
   - Built with `POSITION_INDEPENDENT_CODE ON` and ASan/UBSan in CI.

2. **In-Process Python Runtime (`ml/cpp_runtime.py`, `ml/runtime.py`)**
   - Controlled by `NN_BACKEND=onnx|cpp` (default `onnx`).
   - Loads `CM_INFER_LIB` (default `native/inference/build/libcm_inference.so`) and caches model handle by `(path, mtime)`.
   - Converts `encode_position(fen)` straight to sorted `uint16_t` active indices via `np.flatnonzero`.

3. **Same-CPU Benchmark (`ml/bench_compare.py`)**
   - Runs 1 warm-up + 5 measured runs on 1,000 encoded positions comparing single-thread `onnxruntime` (`intra_op_num_threads=1`) against in-process `libcm_inference.so` (`scalar`, `sparse`, `avx2`), printing JSON with median/p95 µs/pos, speedup ratios, and max abs parity diff.

4. **CI (`ci-wave7.yml`)**
   - Builds Release + ASan/UBSan `libcm_inference.so` on Ubuntu, runs `ctest`, `tests/native/test_c_api_parity.py`, and executes `ml/bench_compare.py` with synthetic weights to record real same-CPU numbers on every PR.
