# Part A Test Report — Independent Testing Team (Team 4)

- **Gate Verdict (Recheck on `a9a264c`):** **PASS** (conditional on GitHub Actions CI green after push; only non-blocking LOW items remain)
- **Prior Gate Verdict (`1393c42` / `9a6c0aa`):** FAIL (DEFECT-1 HIGH, DEFECT-2 MEDIUM — both now **FIXED & VERIFIED**)
- **Branch:** `feat/cpp-replay-detector`
- **Commit Rechecked:** `a9a264c` (`base: merge/integration c8725c3`)
- **Worktree:** `C:\Users\aishw\OneDrive\Desktop\caissaminds-wt-part-a`
- **Date:** 2026-12-28
- **Code Modified by Testing Team:** Docs only on recheck (`docs/tests/part-a.md`, `docs/design/handoff.md`). Prior commit `9a6c0aa` added tests only (`native/replay/tests/test_replay.cpp`, `tests/native/test_offline_replay_integration.py`). Production code was **not** modified by Team 4.

---

## 1. Environment & Toolchain

- **Windows host:** Windows 10 Home Single Language `26H2` (build `26300`), `Python 3.14.2`, `pytest 9.1.1`
- **WSL2 Ubuntu:** `Linux MSI 6.18.33.1-microsoft-standard-WSL2 #1 SMP PREEMPT_DYNAMIC x86_64`
- **C++ toolchain (WSL2):** `g++ (Ubuntu 15.2.0-16ubuntu1) 15.2.0`, `cmake 4.2.3`, `libssl-dev 3.5.5-1ubuntu3.7`, `libpcap-dev 1.10.6-1ubuntu1.2`, `Python 3.14.4` (no `pytest` in WSL2)
- **Note:** Contrary to the initial prompt note, `cmake` and `libpcap-dev` were already present in WSL2, so both standalone `g++` ASan/UBSan and full CMake/libpcap builds of `replay_detector` were executed locally into `/var/tmp/cm-replay-asan`.

---

## 2. Requirements vs Code Audit (`contracts.md` & `part-a.md`)

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | Ethernet/IPv4/TCP strict bounds checks (null, `caplen < 14`, `< 20`, `version != 4`, `ihl < 20`, `total_len < ihl`, `14 + total_len > caplen`, `tcp_seg_len < 20`, `data_offset < 20` or `> tcp_seg_len`, unsigned subtraction) | **PASS** | `packet_parser.cpp:37-91`; verified with IPv4/TCP options (`IHL=6,15`, `doff=6,15`), DF (`0x4000`), padding, `caplen < total_len` |
| 2 | IPv4 fragment skipping (`MF` `0x2000` or offset `0x1FFF`; DF `0x4000` allowed) | **PASS** | `packet_parser.cpp:14,66-69`; `0x2000`, `0x0001`, `0x2001` skipped; `0x4000` and `0x8000` parsed as `Ok` |
| 3 | OpenSSL EVP SHA-256 (no custom SHA-256), lowercase 64-hex | **PASS** | `sha256.cpp:17-45`; matches NIST vectors (`""`, `"abc"`) and raw bytes `{0x80, 0xFF}` |
| 4 | SHA-256 over **raw TCP payload bytes** in both engines & parity | **PASS** | Fixed in `a9a264c` (`check_bytes()` in `replay_attack_detector.py:66`, `offline_replay.py:120`, `test_replay_parity.py:157`). Verified end-to-end across 16 analyzed packets including `b"\x80\xff\xfe\x00replay"` and `b"caf\xc3\xa9"`. |
| 5 | `std::list` + `std::unordered_map` iterator index | **PASS** | `replay_window.hpp:67-68` |
| 6 | `MAX_HASHES = 10000`, **no** separate `MAX_STORED_BYTES` cap | **PASS** | `replay_window.hpp:39-40`; no `MAX_STORED_BYTES` anywhere in `native/replay/` |
| 7 | `4096` B exact stored vs `4097` B oversized (`bytes_stored = false`, `oversized_payload = true`, `reason = "replay_digest_only"`) | **PASS** | `replay_window.cpp:29-34,82-100`; verified in unit tests and live `replay_detector` binary |
| 8 | Exact `>` expiry rule (`==` stays active, `>` expires) | **PASS** | `replay_window.cpp:48,58`; verified at `60.0` vs `60.001` and killed by mutation check |
| 9 | Full-table FIFO eviction **before** lookup | **PASS** | `replay_window.cpp:72-76` runs before `index_.find` at line `79`; verified with `max_hashes = 1, 2, 3` |
| 10 | No timestamp or FIFO position refresh on replay match | **PASS** | `replay_window.cpp:80-102` returns without touching `first_seen_ts` or `order_` |
| 11 | Backwards / non-monotonic timestamps safe (no early stop) | **PASS** | `replay_window.cpp:36-69`; sticky `saw_out_of_order_` full-scans so later-inserted older entries still expire correctly |
| 12 | Exact reason strings (`"new"`, `"replay"`, `"replay_digest_only"`, `"collision_not_replay"`, `"expired_then_new"`) | **PASS** | `replay_window.cpp:88,92,98,117` |
| 13 | CLI exit codes (`0` ok, `1` I/O or libpcap error, `2` bad args or unsupported linktype) | **PASS** | Truncated header -> `1`, corrupt mid-file record -> `1`, linktype `101` -> `2`, 17/17 invalid numeric args -> `2`, valid edge flags (`--max-entry-bytes 0`, `--window 0.0`, `--window 1.5`) -> `0`. |
| 14 | `REPLAY_ENGINE` default `python` + automatic fallback when `cpp` missing/fails | **PASS** | `offline_replay.py:200-219`; missing binary, exit `1`, timeout, `OSError`, bad JSON, and unknown engine string all warn and fall back with `fallback_used=True`. |
| 15 | Output JSON schemas (stdout packet rows, stderr summary) | **PASS** | `main.cpp:136-163`; exact field match to `contracts.md` §5 and `part-a.md` §6 |
| 16 | CLI numeric argument validation | **PASS** | Fixed in `a9a264c` (`main.cpp:26-55`); strict `endptr`, `errno`, `std::isfinite`, and sign checks reject all 17 hostile inputs with exit `2`. |

---

## 3. Exact Commands & Real Output

### 3.1 Baseline Python tests (before edits)
```powershell
pytest tests/native/test_offline_replay_integration.py -v
# 4 passed in 0.12s
pytest tests/phase9/test_replay_attack_detector.py -v
# 7 passed in 0.08s
```

### 3.2 Baseline CMake + ASan/UBSan + libpcap build (WSL2)
```bash
cmake -S native/replay -B /var/tmp/cm-replay-asan -DENABLE_SANITIZERS=ON && \
cmake --build /var/tmp/cm-replay-asan --parallel && \
ctest --test-dir /var/tmp/cm-replay-asan --output-on-failure
```
Result: zero warnings; `1/1 Test #1: test_replay ... Passed 0.02 sec`.

### 3.3 Hostile & Edge Probe on `replay_detector` Binary (WSL2)
```text
NON_ASCII_CPP: 0 True d87d01642f47a0d1901b1dfd2331c9def1bcfc69d8835c6cd911fe4165b804e4
TRUNC_HDR: 1 {"error":"failed to open pcap"}
BAD_LINKTYPE: 2 {"error":"unsupported linktype; expected DLT_EN10MB (1)"}
CORRUPT_REC: 1 {"packets_total":1,"packets_analyzed":1,"packets_skipped":0,"replays":0,"evictions_expired":0,"evictions_full":0,"collisions":0,"oversized":0} rows= 1
EDGE_RC: 0 summary= {"packets_total":7,"packets_analyzed":6,"packets_skipped":1,"replays":3,"evictions_expired":0,"evictions_full":0,"collisions":0,"oversized":2}
  idx 0 len 3 replay False reason new stored True over False
  idx 1 len 3 replay True reason replay stored True over False
  idx 3 len 4096 replay False reason new stored True over False
  idx 4 len 4096 replay True reason replay stored True over False
  idx 5 len 4097 replay False reason new stored False over True
  idx 6 len 4097 replay True reason replay_digest_only stored False over True
CLI window=nan rc= 0 stderr= {"packets_total":2,"packets_analyzed":2,"packets_skipped":0,"replays":1,"evictions_expired":0,"evictions_full":0,"collisions":0,"oversized":0} rows= 2
CLI window=abc rc= 0 stderr= {"packets_total":2,"packets_analyzed":2,"packets_skipped":0,"replays":0,"evictions_expired":1,"evictions_full":0,"collisions":0,"oversized":0} rows= 2
CLI max_hashes=-1 rc= 0 stderr= {"packets_total":2,"packets_analyzed":2,"packets_skipped":0,"replays":1,"evictions_expired":0,"evictions_full":0,"collisions":0,"oversized":0} rows= 2
CLI max_entry_bytes=abc rc= 0 stderr= {"packets_total":2,"packets_analyzed":2,"packets_skipped":0,"replays":1,"evictions_expired":0,"evictions_full":0,"collisions":0,"oversized":2} rows= 2
```

### 3.4 Post-Addition C++ ASan/UBSan Test (`test_replay.cpp`)
```bash
g++ -std=c++17 -Wall -Wextra -Wpedantic -fsanitize=address,undefined -fno-omit-frame-pointer -g -O1 \
  -Inative/replay/include native/replay/src/packet_parser.cpp native/replay/src/replay_window.cpp \
  native/replay/src/sha256.cpp native/replay/tests/test_replay.cpp -lcrypto -o /var/tmp/test_replay_asan && \
  /var/tmp/test_replay_asan
```
Output: `Command exited with code 0.` — `ALL test_replay checks passed.` (zero compiler warnings, zero ASan/UBSan findings).

Added C++ test functions:
- `test_parser_options_padding_and_hostile_bounds`
- `test_exact_4096_vs_4097_and_mixed_collision`
- `test_sha256_known_vectors_and_raw_bytes`
- `test_non_monotonic_later_entry_expiry_and_boundaries`

### 3.5 Post-Addition Python Tests (Windows)
```powershell
pytest tests/native/test_offline_replay_integration.py -v
# 1 failed, 11 passed in 0.40s
# FAILED: test_raw_non_ascii_payload_sha256_matches_raw_bytes
#   expected: d87d01642f47a0d1901b1dfd2331c9def1bcfc69d8835c6cd911fe4165b804e4
#   actual:   ab8d4ca7f7f34513224e9f146ad2ce34312270cbf5e571577491904839ba3dee

pytest tests/phase9/test_replay_attack_detector.py -v
# 7 passed in 0.08s
```

### 3.6 Mutation Check
- **Mutation:** `native/replay/src/replay_window.cpp:48` changed `>` to `>=` in monotonic expiry check.
- **Mutated run:** `Command exited with code 1.`
  ```text
  test_replay_mut: native/replay/tests/test_replay.cpp:115: void {anonymous}::test_normal_replay_and_expiry_boundary(): Assertion `r2.is_replay && r2.reason == "replay"' failed.
  ```
- **Restore verification:** `git diff native/replay/src/replay_window.cpp` returned empty; re-run of `/var/tmp/test_replay_asan` passed (`ALL test_replay checks passed.`).

---

## 4. Recheck Verification on `a9a264c`

- **Windows Python (`pytest 9.1.1`, `Python 3.14.2`):**
  ```powershell
  pytest tests/native/test_offline_replay_integration.py tests/phase9/test_replay_attack_detector.py -v
  # 19 passed in 0.19s
  ```
- **WSL2 Ubuntu CMake Release + ASan/UBSan (`g++ 15.2.0`, `cmake 4.2.3`, `libpcap 1.10.6`, `OpenSSL 3.5.5`):**
  - Release build + `ctest`: `1/1 Test #1: test_replay ... Passed 0.00 sec` (warned on `raw` / `threw` because `-DNDEBUG` strips `assert()` — logged as **DEFECT-8**).
  - ASan + UBSan build + `ctest`: `1/1 Test #1: test_replay ... Passed 0.02 sec` (zero warnings, all assertions executed).
- **Hostile CLI validation probe (17 invalid cases):** `CLI_VALIDATION_ALL_OK count= 17` (all returned exit `2`): `--window nan|inf|-inf|abc|60s|-1|""`, `--max-hashes -1|+1|0|abc|10x|18446744073709551616`, `--max-entry-bytes -1|+1|abc|4096b`. Valid edge args `--max-entry-bytes 0`, `--window 0.0`, `--window 1.5` all returned exit `0`.
- **End-to-end Python <-> C++ parity (`offline_replay.analyze_pcap_replays`):**
  - `E2E_PARITY_OK rows= 16 summary_cpp= {'packets_total': 19, 'packets_analyzed': 16, 'packets_skipped': 3, 'replays': 6, 'evictions_expired': 3, 'evictions_full': 5, 'collisions': 0, 'oversized': 2}` (covers IPv4/TCP options, DF bit, padding, expiry boundary, full table eviction before lookup, backwards timestamps, 5000 B oversized, `b"\x80\xff\xfe\x00replay"`, and `b"caf\xc3\xa9"`).
  - `FRAC_WINDOW_PARITY_OK` (`window_seconds=1.5`: `[False, True, False]` in both engines).
- **Mutation check:** `native/replay/src/replay_window.cpp` was **unchanged** in `a9a264c`, so the `>` -> `>=` mutation kill recorded in §3.6 remains valid.
- **No test weakening check:** `git show a9a264c` confirmed `test_replay_parity.py` added non-ASCII raw bytes and `test_offline_replay_integration.py` strengthened `test_invalid_replay_engine_falls_through_to_python` (`fallback_used is True` + warning asserted). No existing tests were skipped or deleted.

---

## 5. GitHub Actions CI Status

- `gh` CLI is not installed on this machine, so live GitHub Actions status could not be queried locally.
- Prior `handoff.md` notes CI passed on `e256659`. **Please paste the GitHub Actions CI result after pushing `a9a264c` (and this report commit)** before merging `feat/cpp-replay-detector` into `merge/integration`.

---

## 6. Defect Status

| ID | Severity | Status | Location | Summary |
|---|---|---|---|---|
| **DEFECT-1** | **HIGH** | **FIXED** (`a9a264c`) | `security/anomaly/replay_attack_detector.py:66`, `offline_replay.py:120`, `test_replay_parity.py:157` | `check_bytes()` hashes raw TCP payload bytes directly without `latin1`/UTF-8 transcoding. Verified against C++ on `b"\x80\xff\xfe\x00replay"` and `b"caf\xc3\xa9"`. |
| **DEFECT-2** | **MEDIUM** | **FIXED** (`a9a264c`) | `native/replay/src/main.cpp:26-55` | Strict `endptr`/`errno`/`std::isfinite`/sign checks reject all 17 tested hostile numeric args with exit `2`. |
| **DEFECT-3** | **LOW** | **FIXED** (`a9a264c`) | `security/anomaly/offline_replay.py:107`, `replay_attack_detector.py:84` | Fractional `window_seconds` preserved as `float` (verified `1.5` parity). |
| **DEFECT-4** | **LOW** | **FIXED** (`a9a264c`) | `security/anomaly/offline_replay.py:213-217` | Unknown `REPLAY_ENGINE` logs warning and sets `fallback_used=True`. |
| **DEFECT-5** | **LOW** | **OPEN** (non-blocking) | `security/anomaly/offline_replay.py:80,91` | Minimal Python pcap reader accepts only little-endian microsecond magic (`0xA1B2C3D4`) and breaks silently on a truncated packet record mid-file (C++ `libpcap` exits `1`). |
| **DEFECT-6** | **LOW** | **FIXED** (`a9a264c`) | `security/anomaly/offline_replay.py:105-120` | Removed module-global mutation (`REPLAY_WINDOW_SECONDS`, `MAX_HASHES`, `time.time`). |
| **DEFECT-7** | **INFO** | **OPEN** (note) | `native/replay/src/replay_window.cpp:36-38` | `saw_out_of_order_` is sticky (correct behavior; minor O(N) perf note). |
| **DEFECT-8** | **LOW** | **OPEN** (non-blocking) | `native/replay/tests/test_replay.cpp` / `CMakeLists.txt` | CMake `Release` defines `-DNDEBUG`, compiling `<cassert>` `assert()` checks in `test_replay.cpp` into no-ops (caught by `-Wunused-variable` on `raw`/`threw`). ASan+UBSan CI job runs without `-DNDEBUG` so assertions execute there. Recommend replacing `assert()` with a macro that is never stripped by `NDEBUG`. |