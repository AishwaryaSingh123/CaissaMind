# CaissaMinds Final Integration Verification (`merge/integration`)

- **Branch:** `merge/integration` (includes Parts A, B, and C merged in order `A -> B -> C`)
- **Base commits merged:**
  - Part A (`feat/cpp-replay-detector` `e63c387` → merge `6b57398`) — CI **PASS**, Team 4 **PASS** (`docs/tests/part-a.md`)
  - Part B (`feat/nn-evaluator` `117c783` → merge `623a552`) — CI **PASS** (`4411607`, run `52175722896`), Team 4 **PASS** (`docs/tests/part-b.md`)
  - Part C (`feat/cpp-inference` `536bb89` → merge `55b7e37`) — CI **PASS** (`061a21f`), Team 4 **PASS** (`docs/tests/part-c.md`)
- **Machine (Windows host):** Windows, Python `3.14.2`, `pytest 9.1.1`
- **Machine (WSL2 Ubuntu):** `Linux 6.18.33.1-microsoft-standard-WSL2`, GCC `15.2.0`, CMake `4.2.3`, `libpcap 1.10.6`, `OpenSSL 3.5.5`, 12th Gen Intel Core i7-12650H

---

## 1. Fresh-Clone Merge Gate Results

| Stage | Command | Result |
| --- | --- | --- |
| After Merge A (`6b57398`) | `pytest tests/ --ignore=tests/native/test_replay_parity.py -q` + `security/complete/tests/` | **`218 passed, 0 failed, 5 skipped`** + **`5 passed`** |
| After Merge B (`623a552`) | `pytest tests/ --ignore=tests/native/test_replay_parity.py -q` + `security/complete/tests/` | **`238 passed, 5 skipped, 1 failed*`** + **`5 passed`** |
| After Merge C (`55b7e37`) | `pytest tests/ --ignore=tests/native/test_replay_parity.py --ignore=tests/native/test_inference_parity.py -q` + `security/complete/tests/` | **`238 passed, 5 skipped, 1 failed*`** + **`5 passed`** |
| Features-off startup (`55b7e37`) | `REPLAY_ENGINE=python NN_EVAL_ENABLED=false` → `GET /health`, `GET /analysis/nn` | **`health=200`, `nn=503`** |

*\*Only local failure is `tests/ml/test_model_and_export.py::test_onnx_export_parity` because `onnx` is not installed in Windows Python `3.14.2`. Verified **PASS** in GitHub Actions `CI ML Evaluator (Part B)` on Python 3.12 (`4411607`, `21 passed`). The 5 skips are 4 Stockfish tests (no `bin/stockfish.exe` in fresh clone) and 1 LCZero test (no `lc0`).*

---

## 2. End-to-End Parity & Measured Numbers

- **Part A (Python ↔ C++ raw-bytes SHA-256 parity):** `END_TO_END_PARITY_OK packets=14 replays=5 oversized=2 skipped=3` (includes non-ASCII `b"\x80\xff\xfe\x00replay"`).
- **Part B (`50,000` `depth=12` Lichess `2013-01` CC0 1.0 positions, `8,451` games, `test n=4,941`):**
  - Material baseline: `MAE=0.317701`, `RMSE=0.452473`, `sign=0.518721`, `spearman=0.750072`
  - Linear baseline: `MAE=0.354609`, `RMSE=0.459113`, `sign=0.780814`, `spearman=0.756544`
  - `ChessEvalMLP` (`780->256->32->1`): **`MAE=0.294142`, `RMSE=0.423748`, `sign=0.787492`, `spearman=0.775897`** (`best_val_mse=0.173762` at epoch 6)
- **Part C (real 1,000-position parity against Part B `eval_model.cmw`, `832,804` B):**
  - `scalar`: `max_abs_diff = 3.870e-07`, `mean = 6.680e-08`
  - `sparse`: `max_abs_diff = 3.870e-07`, `mean = 6.680e-08`
  - `avx2`:   `max_abs_diff = 3.573e-07`, `mean = 6.899e-08`
- **Part C (`cm_bench`, inference-only, warm-up=1, runs=5, identical `-O3` flags):**
  - `scalar` (GCC auto-vec 16-B SSE2): median `122.5164–124.2695 µs/pos`
  - `sparse` (starts from `b1`, `W1_T`): median `5.5360–5.7651 µs/pos` (`21–22x` vs `scalar`)
  - `avx2` (AVX2+FMA, unaligned `loadu`): median **`1.1423–1.2605 µs/pos`** (`97–109x` vs `scalar`)

---

## 3. Repository Hygiene Scan (`merge/integration`)
- **Tracked files:** `240`
- **Files > 100 KB:** `0` (`[]`)
- **Banned extensions (`.cmw`, `.onnx`, `.pt`, `.zst`, `.pcap`, `.exe`, `.db`, `.sqlite`, `.docx`, `.bin`):** `0` (`[]`)
- **Secret pattern hits (`AKIA`, `ghp_`, `sk-`, PEM private keys, `xox*`):** `0` (`[]`)

---

## 4. Known Non-Blocking Limitations
- Local Windows Python `3.14.2` lacks `onnx`, so `test_onnx_export_parity` and the local ONNX Runtime latency benchmark were not run locally (`test_onnx_export_parity` passed in CI).
- `native/replay/` and `native/inference/` minor LOW hardening notes are documented in `docs/tests/part-a.md` and `docs/tests/part-c.md` (`DEFECT-5` pcap endianness/nsec; `cm_inference.cpp` allocating `raw(file_size)` before checking exact size; `reserved` header field; `bench.cpp` unguarded `std::stoi`).
- `README.md` accurately lists unbuilt future phases (Gemini agents, RAG, WebGazer/MediaPipe persistence, TOTP 2FA, Docker Compose, K8s, Terraform).
- GitHub Actions prints harmless Node.js 20 deprecation warnings for `actions/checkout@v4` and `actions/setup-python@v5`.
