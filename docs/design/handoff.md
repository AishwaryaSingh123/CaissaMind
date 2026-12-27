# CaissaMinds Handoff Log

- **Branch:** `feat/cpp-replay-detector` (worktree: `C:\Users\aishw\OneDrive\Desktop\caissaminds-wt-part-a`)
- **Base:** `merge/integration` (`c8725c3`)
- **Testing Team commit:** `9a6c0aa` (`docs/tests/part-a.md` — original FAIL verdict exposing DEFECT-1 & DEFECT-2)
- **Workspace checkout:** `remake` (`e134efa`) — left untouched with 9 untracked paths and uncommitted `master-parallel.md`

## Done (Defect Fixes — Local, Not Pushed)
- **DEFECT-1 (HIGH) fixed:** Added `ReplayAttackDetector.check_bytes(payload, source_ip, connection_id, timestamp)` hashing raw bytes directly (no `latin1`/UTF-8 transcoding). `check_message()` delegates to `check_bytes()`. Updated `offline_replay.py` and `test_replay_parity.py` to use `check_bytes()` and added non-ASCII `b"\x80\xff\xfe\x00replay"` to the parity test.
- **DEFECT-2 (MEDIUM) fixed:** Strict `endptr` / `errno` / `isfinite` / sign validation for `--window`, `--max-hashes`, and `--max-entry-bytes` in `native/replay/src/main.cpp`.
- **DEFECT-3 (LOW) fixed:** Fractional `window_seconds` preserved via per-instance `window_seconds` on `ReplayAttackDetector`.
- **DEFECT-4 (LOW) fixed:** Unknown `REPLAY_ENGINE` logs a warning and sets `fallback_used=True` (updated `test_invalid_replay_engine_falls_through_to_python` to assert `True` + warning).
- **DEFECT-6 (LOW) fixed:** Removed module-global mutation of `REPLAY_WINDOW_SECONDS` / `MAX_HASHES` in `offline_replay.py`.

## Verification Results
- **WSL2 Ubuntu (`g++ 15.2.0`, `cmake 4.2.3`, `libpcap 1.10.6`, `OpenSSL 3.5.5`):**
  - Release CMake + `ctest`: `100% tests passed, 0 tests failed out of 1` (0.01s)
  - ASan + UBSan CMake + `ctest`: `100% tests passed, 0 tests failed out of 1` (0.07s)
  - Invalid CLI args (`--window nan|abc|-1`, `--max-hashes -1|0`, `--max-entry-bytes abc`): all exit `2` (`CLI_CHECKS_OK`)
  - End-to-end Python ↔ C++ parity (14 analyzed packets incl. non-ASCII raw bytes, 5000 B oversized, full table, expiry boundary, backwards timestamps): `END_TO_END_PARITY_OK packets=14 replays=5 oversized=2 skipped=3`
- **Windows Python 3.14.2:**
  - `pytest tests/native/test_offline_replay_integration.py tests/phase9/test_replay_attack_detector.py -v`: **`19 passed in 0.23s`**

## Next
1. **Team 4 recheck on `a9a264c`: PASS** (`docs/tests/part-a.md` updated; DEFECT-1/2/3/4/6 verified fixed).
2. Wait for user approval to push `feat/cpp-replay-detector` (`9a6c0aa`, `a9a264c`, recheck docs commit) to `origin` and confirm GitHub Actions CI passes.
3. Part B (`feat/nn-evaluator`) design doc `docs/design/part-b.md` awaits approval in `C:\Users\aishw\OneDrive\Desktop\caissaminds-wt-part-b`.

## Open Notes
- `DEFECT-5` (LOW, non-blocking): big-endian/nanosecond pcap reader & truncated record warning in `offline_replay.py`.
- `DEFECT-8` (LOW, non-blocking): CMake `Release` defines `-DNDEBUG`, compiling `<cassert>` `assert()` checks in `test_replay.cpp` into no-ops (causing `-Wunused-variable` on `raw` / `threw`). ASan+UBSan CI job runs without `-DNDEBUG`, so all assertions execute there.
