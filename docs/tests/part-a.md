# Part A Test Report — Independent Testing Team (Team 4)

- **Gate Verdict:** **FAIL** (blocked on **DEFECT-1**: High/Medium contract & cross-engine parity defect on non-ASCII raw TCP payloads)
- **Branch:** `feat/cpp-replay-detector`
- **Commit Tested:** `1393c42` (`base: merge/integration c8725c3`)
- **Worktree:** `C:\Users\aishw\OneDrive\Desktop\caissaminds-wt-part-a`
- **Date:** 2026-12-28
- **Code Modified by Testing Team:** Tests & docs only (`native/replay/tests/test_replay.cpp`, `tests/native/test_offline_replay_integration.py`, `docs/tests/part-a.md`, `docs/design/handoff.md`). Production code was **not** modified (mutation check was restored cleanly).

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
| 4 | SHA-256 over **raw TCP payload bytes** in both engines & parity | **FAIL** | **DEFECT-1:** C++ hashes raw bytes (`d87d0164...`); Python `offline_replay.py:123` decodes `latin1` then `replay_attack_detector.py:60` calls `.encode()` (UTF-8), hashing `b"\xc2\x80\xc3\xbf"` (`ab8d4ca7...`). Masked in `test_replay_parity.py:157` by same `decode("latin1")`. |
| 5 | `std::list` + `std::unordered_map` iterator index | **PASS** | `replay_window.hpp:67-68` |
| 6 | `MAX_HASHES = 10000`, **no** separate `MAX_STORED_BYTES` cap | **PASS** | `replay_window.hpp:39-40`; no `MAX_STORED_BYTES` anywhere in `native/replay/` |
| 7 | `4096` B exact stored vs `4097` B oversized (`bytes_stored = false`, `oversized_payload = true`, `reason = "replay_digest_only"`) | **PASS** | `replay_window.cpp:29-34,82-100`; verified in unit tests and live `replay_detector` binary |
| 8 | Exact `>` expiry rule (`==` stays active, `>` expires) | **PASS** | `replay_window.cpp:48,58`; verified at `60.0` vs `60.001` and killed by mutation check |
| 9 | Full-table FIFO eviction **before** lookup | **PASS** | `replay_window.cpp:72-76` runs before `index_.find` at line `79`; verified with `max_hashes = 1, 2, 3` |
| 10 | No timestamp or FIFO position refresh on replay match | **PASS** | `replay_window.cpp:80-102` returns without touching `first_seen_ts` or `order_` |
| 11 | Backwards / non-monotonic timestamps safe (no early stop) | **PASS** | `replay_window.cpp:36-69`; sticky `saw_out_of_order_` full-scans so later-inserted older entries still expire correctly |
| 12 | Exact reason strings (`"new"`, `"replay"`, `"replay_digest_only"`, `"collision_not_replay"`, `"expired_then_new"`) | **PASS** | `replay_window.cpp:88,92,98,117` |
| 13 | CLI exit codes (`0` ok, `1` I/O or libpcap error, `2` bad args or unsupported linktype) | **PASS (with DEFECT-2)** | Truncated header -> `1`, corrupt mid-file record -> `1`, linktype `101` -> `2`; however hostile numeric args return `0` (see **DEFECT-2**) |
| 14 | `REPLAY_ENGINE` default `python` + automatic fallback when `cpp` missing/fails | **PASS (with DEFECT-4)** | `offline_replay.py:202-219`; verified missing binary, exit 1, timeout, `OSError`, bad JSON; invalid engine string silently runs Python with `fallback_used=False` |
| 15 | Output JSON schemas (stdout packet rows, stderr summary) | **PASS** | `main.cpp:94-121`; exact field match to `contracts.md` §5 and `part-a.md` §6 |
| 16 | CLI numeric argument validation | **FAIL** | **DEFECT-2:** `--window nan`, `--window abc`, `--max-hashes -1`, `--max-entry-bytes abc` all exit `0` silently |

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

## 4. GitHub Actions CI Status

- `gh` CLI is not installed on this machine, so the Testing Team could not query the live GitHub Actions status of commit `1393c42`.
- Prior `handoff.md` notes CI passed on `e256659`; **please paste the GitHub Actions CI result for commit `1393c42`** before merging (note also that the newly added `test_raw_non_ascii_payload_sha256_matches_raw_bytes` is expected to fail CI until **DEFECT-1** is fixed).

---

## 5. Open Defects

| ID | Severity | Location | Description | Recommended Fix |
|---|---|---|---|---|
| **DEFECT-1** | **HIGH** (Gate Blocker) | `security/anomaly/offline_replay.py:123`, `tests/native/test_replay_parity.py:157` | Passing `payload.decode("latin1")` into `ReplayAttackDetector.check_message()` (which calls `.encode()` UTF-8 at `replay_attack_detector.py:60`) re-encodes every byte `0x80..0xFF` into 2 UTF-8 bytes. Python emits a wrong SHA-256 for any binary/TLS/UTF-8 non-ASCII TCP payload and disagrees with C++ `replay_detector`. `test_replay_parity.py` hides this with the same `decode("latin1")` call. | Add raw-bytes hashing path (or `check_bytes` / internal hash helper matching `ReplayAttackDetector` window logic) in `offline_replay.py`, and compare against raw `hashlib.sha256(payload)` in `test_replay_parity.py` including non-ASCII fixtures. |
| **DEFECT-2** | **MEDIUM** | `native/replay/src/main.cpp:36-41,48` | CLI numeric parsing uses `std::strtod`/`std::strtoull` without `endptr`, sign, or `std::isfinite` checks. `--window nan` bypasses `< 0.0` (disabling expiry silently), `--window abc` becomes `0.0`, `--max-hashes -1` wraps to `UINT64_MAX`, and `--max-entry-bytes abc` becomes `0`. | Parse with `endptr` + `errno`, reject leading `-` for unsigned args, reject trailing chars, and require `std::isfinite(window_seconds) && window_seconds >= 0.0`; return exit code `2`. |
| **DEFECT-3** | **LOW** | `security/anomaly/offline_replay.py:113` | `rad.REPLAY_WINDOW_SECONDS = int(window_seconds)` truncates fractional window values (e.g., `0.5` -> `0`, `1.5` -> `1`), unlike C++ `double`. | Preserve float window in Python offline wrapper (without mutating global `rad.REPLAY_WINDOW_SECONDS` if possible). |
| **DEFECT-4** | **LOW** | `security/anomaly/offline_replay.py:202-219` | Invalid `REPLAY_ENGINE` values (e.g., `"invalid-engine"`) silently run Python with `fallback_used: False` and no warning logged. | Log a warning (or reject / set `fallback_used = True`) when `REPLAY_ENGINE` is neither `"python"` nor `"cpp"`. |
| **DEFECT-5** | **LOW** | `security/anomaly/offline_replay.py:81,92` | Minimal Python pcap reader accepts only little-endian microsecond magic (`0xA1B2C3D4`) and breaks silently on a truncated packet record mid-file (C++ `libpcap` exits `1`). | Document or support big-endian/nanosecond magic and report truncated packet records explicitly. |
| **DEFECT-6** | **LOW** | `security/anomaly/offline_replay.py:111-114,122` | Mutates module globals (`rad.REPLAY_WINDOW_SECONDS`, `rad.MAX_HASHES`) and patches `rad.time.time` during execution — not thread-safe under concurrent calls. | Avoid mutating module globals in production wrapper (pass window/max/now directly or use a lock). |
| **DEFECT-7** | **INFO** | `native/replay/src/replay_window.cpp:36-38` | `saw_out_of_order_` is sticky: a single backwards timestamp permanently switches the window to O(N) full scans for the rest of the run. This is **correct** (prevents missed expiries when later-inserted older entries expire before earlier ones), and only impacts worst-case performance. | Optionally note in design docs (`part-a.md:78` inaccurately implies per-packet fallback). |
