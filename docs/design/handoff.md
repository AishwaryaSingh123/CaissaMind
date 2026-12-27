# CaissaMinds Handoff Log

- **Branch:** `feat/cpp-replay-detector` (worktree: `C:\Users\aishw\OneDrive\Desktop\caissaminds-wt-part-a`)
- **Base:** `merge/integration` (`c8725c3`)
- **Workspace checkout:** `remake` (`e134efa`) — left untouched with 9 untracked paths and uncommitted `master-parallel.md`
- **Archive branch:** `origin/legacy-main` (`7894035 First commit`) — unrelated history, preserved as archive only

## Done
- Stage 0.1–0.5 complete; `merge/integration` pushed at `c8725c3`.
- `89cf28c`: Revised `docs/design/contracts.md` and `docs/design/part-a.md`.
- `e256659`: Implemented `native/replay/`, `tests/native/test_replay_parity.py`, and `.github/workflows/ci-replay.yml`. Pushed to `origin/feat/cpp-replay-detector`.
- **GitHub Actions CI (`CI Replay Detector (Part A)`) PASSED** on `e256659` (only warning: Node.js 20 deprecation notice for `actions/checkout@v4`, `actions/setup-python@v5`).
- `1393c42`: Team 5 integration (`security/anomaly/offline_replay.py`, `tests/native/test_offline_replay_integration.py`, `.github/workflows/ci-replay.yml`). Pushed to `origin/feat/cpp-replay-detector`.
- **Part A Testing Team (Team 4) gate completed — Verdict: FAIL.** Report at `docs/tests/part-a.md`.
  - C++ `test_replay.cpp` (with new edge/hostile cases) passed under `g++ 15.2.0 -Wall -Wextra -Wpedantic -fsanitize=address,undefined` and CMake+libpcap build in WSL2; mutation check (`>` -> `>=`) killed as expected and restored cleanly.
  - Found **DEFECT-1 (HIGH, gate blocker):** `offline_replay.py:123` (and `test_replay_parity.py:157`) decode raw TCP payload bytes as `latin1` before `ReplayAttackDetector.check_message()` UTF-8 encodes them, causing wrong SHA-256 and Python↔C++ mismatch on any byte `>= 0x80` (`test_raw_non_ascii_payload_sha256_matches_raw_bytes` fails).
  - Found **DEFECT-2 (MEDIUM):** `native/replay/src/main.cpp:36-41,48` accepts `--window nan`, `--window abc`, `--max-hashes -1`, `--max-entry-bytes abc` with exit code `0`.
  - Found **DEFECT-3..6 (LOW):** fractional `window_seconds` truncated via `int()`, invalid `REPLAY_ENGINE` silent fallthrough, little-endian-only/silent-truncation pcap reader, global mutation thread-safety.

## Next
1. **Do NOT push or merge** until **DEFECT-1** (and ideally **DEFECT-2**) are fixed by Team 2/Team 5 and re-verified by Team 4.
2. Confirm GitHub Actions CI status for commit `1393c42` (`gh` CLI unavailable locally).
3. After fixes pass re-test and CI is green, merge Part A PR into `merge/integration`, then move to **Part B (`feat/nn-evaluator`)**.

## Open Problems
- Minor CI warning: `actions/checkout@v4` and `actions/setup-python@v5` target Node.js 20 (non-blocking).
- Performance benchmark (median of 5 runs, `perf`/`callgrind`) and optional x86 CRC32 pre-filter not yet run.
