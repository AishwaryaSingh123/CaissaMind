# CaissaMinds Extension — Shared Contracts

Status: **DRAFT — awaiting approval** (Stage 0, Step 5)
Applies to: Part A (`feat/cpp-replay-detector`), Part B (`feat/nn-evaluator`), Part C (`feat/cpp-inference`).

---

## 1. Feature Encoding (Part B ↔ Part C)

Position is encoded from the **side to move's perspective** (if Black to move, vertically mirror ranks `r -> 7 - r` and swap piece colors `white <-> black`).

Total input dimension: **`780` `float32` values** (sparse binary `0.0` or `1.0`).

| Slice | Count | Definition |
|---|---|---|
| `[0 .. 767]` | `768` | Piece-square planes: `index = piece_type * 64 + rank * 8 + file` (ranks `0..7` from side-to-move's 1st rank to 8th rank; files `0..7` for `a..h`) |
| `[768 .. 771]` | `4` | Castling rights from side-to-move's view: `0 = own kingside`, `1 = own queenside`, `2 = opp kingside`, `3 = opp queenside` |
| `[772 .. 779]` | `8` | En passant file one-hot (`a..h`): `1.0` at `772 + ep_file` **only when a legal en passant capture exists** (e.g., `board.has_legal_en_passant()` in `python-chess`), otherwise all `0.0` (not set after every double pawn push) |

*(Canonical input size: `INPUT_SIZE = 780` = `768 + 4 + 8`.)*

- **Piece type order (`0..11`):**
  - `0 = own pawn`, `1 = own knight`, `2 = own bishop`, `3 = own rook`, `4 = own queen`, `5 = own king`
  - `6 = opp pawn`, `7 = opp knight`, `8 = opp bishop`, `9 = opp rook`, `10 = opp queen`, `11 = opp king`
- **Square indexing:** `rank = 0` is side-to-move's back rank (`1` for White, `8` for Black after mirror); `file = 0` is `a`, `file = 7` is `h`.
- **Example:** Side-to-move's pawn on `e2` (White) → `piece = 0`, `rank = 1`, `file = 4` → `index = 0 * 64 + 1 * 8 + 4 = 12`. Black pawn on `e7` when Black to move → mirrored to `own` pawn on `e2` → `index = 12`.
- **Active features count:** At most `32` pieces + `4` castling + `1` en passant = **`37` non-zero indices** (used for Part C sparse accumulation).

### Target / Label Scaling & Evaluation Metrics (Part B)
- Score is always from the **side to move's perspective** (positive = advantage for the player to move).
- Mate scores mapped to `±10000 cp` (e.g., `+M3 -> +10000`, `-M3 -> -10000`).
- Clipped to `[-1500, +1500] cp`, then scaled to `[-1.0, +1.0]` via `y = tanh(cp_clipped / 400.0)` (documented and recorded in metadata).
- **Shared evaluation metrics & units:** Error (`MAE`, `RMSE`) is reported in **scaled target units `y ∈ [-1, +1]`** (primary comparison unit). Sign accuracy (`sign(pred) == sign(y)`) and Spearman rank correlation are also reported on the untouched test split. **Both baselines (material count and linear model) and the neural network must predict and be evaluated against the exact same target `y`**, on the exact same game-level split.

---

## 2. Network Architecture & Binary Weight Format (Part B → Part C)

MLP architecture: **`780 -> 256 -> 32 -> 1`**
- Hidden layer 1: `Linear(780, 256)` + `ReLU`
- Hidden layer 2: `Linear(256, 32)` + `ReLU`
- Output layer: `Linear(32, 1)` + `tanh` (outputs score in `[-1.0, +1.0]`)

*(Note: ONNX model `.onnx` is exported alongside the binary weight file for parity checks and ORT benchmarking.)*

### Binary Weight File (`.cmw`, little-endian)
*(Note: `.gitignore` ignores `*.bin` and large datasets; use extension **`.cmw`**. **Do not commit `.cmw` weight files** — even a fixed-seed test file has the exact same size (`832,804` bytes) as a real model; generate test weight files dynamically inside tests instead.)*

| Offset | Size (bytes) | Field | Value / Notes |
|---|---|---|---|
| `0` | `4` | `magic` | ASCII `"CMW1"` (`0x43 0x4D 0x57 0x31`) |
| `4` | `4` | `version` | `uint32` = `1` |
| `8` | `4` | `input_size` | `uint32` = `780` |
| `12` | `4` | `hidden1_size` | `uint32` = `256` |
| `16` | `4` | `hidden2_size` | `uint32` = `32` |
| `20` | `4` | `output_size` | `uint32` = `1` |
| `24` | `4` | `activation_id` | `uint32` = `1` (`ReLU`, `ReLU`, `tanh`) |
| `28` | `4` | `reserved` | `uint32` = `0` |
| `32` | payload | tensors | Contiguous IEEE-754 `float32`, row-major (`[out_features, in_features]`): `W1 (256×780)`, `b1 (256)`, `W2 (32×256)`, `b2 (32)`, `W3 (1×32)`, `b3 (1)` |

- Total exact payload bytes for `780 -> 256 -> 32 -> 1`: `(256*780 + 256 + 32*256 + 32 + 32 + 1) * 4 = 832,772` bytes.
- Total exact file size: `32 + 832,772 = 832,804` bytes.
- Part C **must** reject wrong magic, unsupported version, mismatched dimensions, truncated files, trailing garbage bytes, and `NaN`/`Inf` weights.

---

## 3. Part A Replay Rule (Exact Parity with Python)

Matches [replay_attack_detector.py](../../security/anomaly/replay_attack_detector.py):
- **What Python really stores & compares:** Lines `40`, `60`, `74`, `111` store **only the lowercase hex SHA-256 digest** and timestamp in `OrderedDict[str, float]` (`self._seen[msg_hash] = now`). Python does **not** store or compare raw payload bytes.
- **Hash algorithm:** SHA-256 (lowercase hex, 64 chars) over raw TCP payload bytes.
- **C++ collision guard & memory cap:** After a SHA-256 match, C++ compares stored raw bytes byte-for-byte before declaring a replay, bounded by:
  - `MAX_HASHES = 10000` entries (exact match to Python)
  - `MAX_PAYLOAD_BYTES_PER_ENTRY = 4096` bytes (4 KiB; `10000 × 4096 = 40,960,000` bytes ≈ 39.06 MiB max payload storage — **no** separate `MAX_STORED_BYTES` cap, so C++ never evicts an entry Python would keep)
  - **Oversized payloads (`payload_len > MAX_PAYLOAD_BYTES_PER_ENTRY`):** Hash the full payload with SHA-256 for digest lookup, store **no** raw bytes (`bytes_stored = false`, `oversized_payload = true`), and on a digest match emit `reason: "replay_digest_only"` (cannot byte-compare). Before lookup/insertion, evict expired entries (`packet_ts - first_seen_ts > REPLAY_WINDOW_SECONDS`), then evict oldest entries (FIFO) while `size >= MAX_HASHES`.
- **Replay match & out-of-order timestamps (verified in `replay_attack_detector.py:62-112`):**
  - Full-table eviction runs **before** lookup (lines `71–72` before `74`), so replaying the oldest entry when the table is full evicts it first and reports `is_replay = false`.
  - A replay match does **not** refresh the entry's timestamp or FIFO position (lines `74–109` return without calling `move_to_end`).
  - When timestamps go backwards (`packet_ts < first_seen_ts`), `packet_ts - first_seen_ts` is negative (not `> REPLAY_WINDOW_SECONDS`), so existing entries are kept untouched; expiry checks must handle non-monotonic timestamps safely (scan all entries, not early-stop at front).
- **Window expiry:** Entry is expired when `packet_ts - first_seen_ts > REPLAY_WINDOW_SECONDS` (default `60`). Strictly greater (`>`) — exact boundary (`==`) is **still active** (replay).
- **Bounded table eviction order:** Before lookup/insertion, evict expired entries; then enforce `MAX_HASHES` via FIFO eviction of oldest inserted entries (lines `62–72` before `74`).
- **Test timestamps:** Parity tests **must** pass the **same `.pcap` packet timestamps** to both the Python and C++ detectors (never wall-clock `time.time()` in Python parity tests).
- **Packet scope:** Ethernet (linktype `1`) + IPv4 + TCP with payload length `> 0`. Skip non-IPv4, non-TCP, empty-payload, truncated, or malformed packets with explicit counters/errors (never out-of-bounds reads).
- **Known limitation:** Because payloads are keyed globally by SHA-256/bytes across the time window (matching Python), identical payloads on different TCP connections or legitimate TCP retransmissions may be flagged as replays.

---

## 4. Environment Variables / Settings

| Variable | Default | Owner | Purpose |
|---|---|---|---|
| `REPLAY_ENGINE` | `python` | Part A | `python` or `cpp` for offline `.pcap` replay analysis (falls back to `python` if binary missing/fails) |
| `REPLAY_CPP_BIN` | `native/replay/build/replay_detector` | Part A | Path to C++ replay detector executable |
| `REPLAY_WINDOW_SECONDS` | `60` | Shared | Replay window length in seconds |
| `NN_EVAL_ENABLED` | `false` | Part B | Feature flag for experimental neural-network evaluation endpoint |
| `NN_MODEL_PATH` | *(unset)* | Part B | Path to exported `.onnx` or `.pt` model (missing → HTTP `503`) |
| `INFERENCE_CPP_BIN` | `native/inference/build/cm_infer` | Part C | Path to C++ inference CLI tool |

Existing required backend/admin variables are unchanged (`JWT_SECRET` or `SECRET_KEY`, `ADMIN_PASSWORD`, `ADMIN_JWT_SECRET`).

---

## 5. Output Formats

### Part A — JSON Lines (one JSON object per analyzed TCP payload packet)
```json
{"index":0,"ts":1700000000.123456,"src_ip":"203.0.113.10","dst_ip":"127.0.0.1","src_port":50000,"dst_port":8000,"payload_len":42,"sha256":"...64hex...","is_replay":false,"reason":"new"}
```
`reason` values: `"new"`, `"replay"`, `"replay_digest_only"`, `"collision_not_replay"`, `"expired_then_new"`. Summary line (or stderr JSON): `{"packets_total":N,"packets_analyzed":M,"packets_skipped":K,"replays":R,"evictions_expired":E,"evictions_full":F,"collisions":C,"oversized":O}`.

### Part B — Experimental API (`GET /analysis/nn?fen=...`)
- Feature off (`NN_EVAL_ENABLED=false`) or model missing → HTTP `503 Service Unavailable` with clear `detail`.
- Invalid FEN → HTTP `422 Unprocessable Entity`.
- Success (`200`):
```json
{"fen":"...","score_norm":0.12,"score_cp_approx":48,"side_to_move":"white","model_version":"v1","experimental":true}
```
- Rate-limited (`@limiter.limit("120/minute")`), matching existing guest analysis endpoints.

### Part C — CLI Output (`cm_infer --weights <path> --features <json|stdin>`)
```json
{"score_norm":0.12,"backend":"avx2","elapsed_us":4.2}
```
Exit codes: `0` ok, `1` runtime/I/O error, `2` invalid/corrupt weight file or bad input.

---

## 6. Folder & File Ownership

| Branch | Owns | Shared Files (small separate commits, report explicitly) |
|---|---|---|
| `feat/cpp-replay-detector` (Part A) | `native/replay/**`, `docs/design/part-a.md`, `docs/tests/part-a.md`, `tests/native/test_replay_*.py`, `.github/workflows/ci-replay.yml` | `security/anomaly/*` wrapper hook (if wired behind `REPLAY_ENGINE`), `.gitignore` |
| `feat/nn-evaluator` (Part B) | `ml/**`, `requirements-ml.txt`, `docs/design/part-b.md`, `docs/tests/part-b.md`, `tests/ml/**`, `.github/workflows/ci-ml.yml` | `backend/routers/analysis.py` (experimental route only), `.env.example`, `.gitignore` |
| `feat/cpp-inference` (Part C) | `native/inference/**`, `docs/design/part-c.md`, `docs/tests/part-c.md`, `tests/native/test_inference_*.py`, `.github/workflows/ci-inference.yml` | `.gitignore` |
| Final integration stage | `README.md`, `docs/tests/final.md` | — |
