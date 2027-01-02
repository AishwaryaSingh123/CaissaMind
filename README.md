# CaissaMinds

![Python](https://img.shields.io/badge/Python-3.14-3776AB?style=for-the-badge&logo=python&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-007ACC?style=for-the-badge&logo=typescript&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)

*Your personal, AI-powered chess coaching application — performance-first architecture moving from a local full-stack build to production deployment.*

## WHAT IS CAISSAMINDS

CaissaMinds is a chess coaching and security-learning platform combining:
- An HTML/Tailwind/TypeScript frontend (Vite, `chess.js`, `chessground`).
- A FastAPI backend (`32` unique endpoints — `31` HTTP + `1` WebSocket, mounted at both `""` and `"/api"`) supporting authentication, Chess.com/Lichess/PGN imports, live rooms, targeted & daily puzzles, blind-spot storage, support tickets, and multi-engine adapters.
- An isolated security suite (`security/admin_panel` on port `9000` with `30` routes, `security/support_panel` on port `9001` with `1` route, anomaly detectors, PCAP/XML/SQLite export, and detached Crypto Lab on port `8765` with `10` routes — **`73` unique routes total across all 4 servers**).
- Optional high-performance ML & C++17 extensions (`ml/`, `native/replay/`, `native/inference/`) behind feature flags.

Planned production capabilities — **not yet implemented** — include Redis hot state & WebSocket Pub/Sub, Redpanda/Redis Streams async queues, Gemini Flash streaming multi-agent coaching with Qdrant/`pgvector` RAG, PostgreSQL 17 + PgBouncer (covering the opening tree & blunders without Neo4j), client-side MediaPipe + WebGazer Web Worker tracking, Admin TOTP 2FA, LiveKit SFU voice, Telegram webhooks, Docker Compose, k6 load testing, Kubernetes (EKS), and Terraform.

## CURRENT BUILD STATUS

| Phase | What | Status |
|---|---|---|
| Phase 1 | HTML + Tailwind CSS (Static Frontend) | Implemented (`frontend/*.html`, `admin/*.html`, `support/*.html`) |
| Phase 2 | TypeScript Interactive Frontend | Implemented (`npx tsc --noEmit` + Vite build; see CI) |
| Phase 3 | Core Backend (FastAPI, Auth, Games, Rooms, Puzzles, Blind Spots, Support Tickets) | Implemented (SQLite fallback default; MongoDB/Redis optional) |
| Phase 4 | Chess Engine Adapters (Stockfish, Maia, LCZero, Syzygy, Opening DB, SAN Validator, Consensus) | Implemented (falls back when external engines/binaries are offline) |
| Phase 5–8 | Gemini Flash Multi-Agent Coaching, RAG, Voice/Telegram, Live Eye & Face Tracking | Planned (see [Wave Roadmap](#locked-in-performance-first-stack--wave-plan)) |
| Phase 9 | Security Suite (Anomaly Detectors, PCAP Export, Admin Panel, Support Portal, Crypto Lab) | Implemented (`tshark`/PyShark sim fallback; TOTP 2FA planned in Wave 2) |
| Phase 10–12 | Docker Compose, k6 Load Testing, EKS (Kubernetes), Terraform | Planned (Waves 5 & 8; `security/Dockerfile.security` exists) |
| Parts A/B/C | C++17 Replay Detector, PyTorch/ONNX Evaluator (`50k` `depth=12`), C++17 `CMW1` AVX2+FMA Inference | Implemented behind feature flags (`REPLAY_ENGINE`, `NN_EVAL_ENABLED`) |

## FEATURES

### WORKING
- **Frontend UI & Interactive Pages (`frontend/src/`):** `chessground` + `chess.js` pages for `analysis`, `blindfold` (`BlindFoldController`), `gameReview`, `puzzles` (`PuzzleEngine`), `room` (`RoomSocket` + `ReconnectManager`), and `sparring`, plus `ArchetypeQuiz`, `PremiumGate`, `CriticalSectorAnalyser`, and `GazeHeatmap` modules.
- **Auth & Access Control:** `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, and `POST /auth/refresh` (`backend/routers/auth.py`, `backend/services/auth_service.py`). Currently uses **`pbkdf2_sha256`** via `passlib` and **Bearer JWT tokens** (no cookies) with in-memory JTI revocation on logout. Missing/invalid tokens always return `401` regardless of `APP_ENV`.
- **Games, Rooms, Puzzles & Support Tickets:** Chess.com/Lichess import, PGN upload, ownership-checked `GET /games/{game_id}` and `/games/user/{user_id}`, live rooms (`POST /rooms`, `/join`, `GET /rooms/code/{code}`, `/leave`, `PATCH /settings`, WS `/rooms/ws/{room_id}`), targeted/daily official puzzles (`official_puzzle_service.py`), sample/demo seeders (`sample_game_history.py`, `seed_demo_data.py`), and `support_tickets.py` (`4` endpoints).
- **Blind Spots & Archetypes:** `GET /coaching/blindspots/{user_id}` (owner-only auth, `403` cross-user) plus `backend/services/archetype_service.py` and `blind_spot_service.py`.
- **Chess Engine Layer (`backend/chess_engine/`):** `engine_router`, `stockfish_client`, `maia_client`, `lczero_client`, `tablebase_client`, `opening_db_client`, `pgn_parser`, `san_validator`, and `multi_engine_consensus`.
- **Security Suite & CLI Tools (`security/`):**
  - Anomaly detectors (`brute_force`, `port_scan`, `replay_attack`, `offline_replay`, `ip_fingerprinter`, `packet_simulator`, `pcap_exporter`, `anomaly_logger`) + `security/monitor.py` (simulation fallback when `tshark` is absent).
  - Isolated Admin Panel (port `9000`, `30` routes across `banned`, `logs`, `forensics`, `metrics`, `simulations`, `crypto_tickets`, `crypto_performance`; all `6` `/admin/banned/*` endpoints enforce IP whitelist + admin JWT).
  - Support Portal (port `9001`, server-managed-key encrypted tickets — **not** true E2E) and detached Crypto Lab (port `8765`, `security/complete/`, `5/5` tests pass).
  - Root utilities: `cli_inspect.py` (formatted SQLite event & XML report inspector) and `demo_security_features.py`.

### PARTLY WORKING / STUBS & KNOWN CAVEATS
- **Face & Eye Tracking:** `EyeTrackingController.ts` checks `window.TobiiSDK` / `window.webgazer` globals (no npm packages yet). `POST /face-scores` authenticates and rate-limits, but **does not persist scores to DB yet** (Wave 1).
- **LLM Guard Middleware:** `backend/middleware/llm_input_guard.py` and `llm_output_validator.py` exist (hardened in Wave 0 to return `JSONResponse(400)` and match both `/coaching` and `/api/coaching`), waiting for Wave 3's live Gemini Flash pipeline.
- **Hot State & Scaling Caveats:**
  - `banned_ip_firewall_middleware` (`backend/main.py`) currently queries SQLite per request and trusts `X-Forwarded-For` with fail-open error handling (moved to Redis SET / edge WAF + `TRUSTED_PROXIES` in Waves 1–2).
  - `_revoked_jtis` (`auth_service.py`) and `_active_rooms` / `_room_connections` (`rooms.py`) are single-process in-memory structures (moved to Redis + Pub/Sub in Wave 1).
  - Routers are mounted at both `""` and `"/api"` for frontend compatibility.
- **Admin Panel TOTP 2FA:** Not enabled yet (password + IP whitelist + JWT only; `pyotp` planned in Wave 2). On hosts where `psutil.net_connections()` raises `RuntimeError`, `/admin/forensics/capture` reports `network_connections_status: "unavailable"` and `/admin/traffic` returns `503`.
- **Databases:** Defaults to SQLite (`./data/caissaminds.db`). MongoDB (`MONGODB_URL`) and Redis (`backend/database/redis_client.py`) are optional/not yet wired into caching.

## LOCKED-IN PERFORMANCE-FIRST STACK & WAVE PLAN

Optimized for **deployed tail latency (p95/p99), throughput, concurrency, and horizontal scaling**. See `docs/design/wave0-plan.md` for the detailed migration roadmap.

### Target Production Stack

| Layer | Locked-In Choice (Fastest) | Why It Beats Alternatives |
|---|---|---|
| **API Runtime** | **FastAPI + Uvicorn (`uvloop` + `httptools`)** behind Nginx/ALB | Async low-overhead HTTP/WS; CPU work isolated off event loop |
| **Primary DB & Opening Tree** | **PostgreSQL 17 + PgBouncer** (covering B-tree indexes, `JSONB` GIN, **recursive CTEs / `ltree`** for opening tree + blunders) | Single ACID store; handles opening trees & blunder correlations without running Neo4j (which adds a JVM hop & `1–2 GB` RAM) |
| **Hot State, Cache & Firewall** | **Redis** (live room/clock state, **WS Pub/Sub**, FEN eval cache, JWT JTI TTL set, IP ban SET) | Sub-ms shared state across pods; eliminates per-request SQLite firewall & MongoDB hot-path writes |
| **Async Event Queue** | **Redpanda** (Kafka-compatible C++, zero JVM GC) + **Redis Streams** for lightweight jobs | Tighter p99 than JVM Kafka; vastly faster throughput than Celery |
| **Vector Search / RAG** | **Qdrant** (Rust HNSW + payload filtering; `pgvector` HNSW viable for `<1M` vectors) | Sub-10 ms p99 filtered retrieval; beats ChromaDB on concurrency & latency |
| **LLM Coaching** | **Google Gemini Flash (streaming)** + **Redis response cache** | TPU-backed low TTFT & concurrency (`<1 ms` on cache hit); vLLM optional if self-hosting |
| **Chess Engines & NN** | **Warm Stockfish UCI worker pool** (CPU-pinned pods) + **in-process C++17 `CMW1` AVX2+FMA** (`pybind11`/`ctypes`) | `1.14–1.26 µs/pos` (`~800k pos/s/core`), zero subprocess spawn overhead |
| **Auth / Hashing** | **Stateless JWT + Redis JTI TTL** + **`Argon2id`** offloaded via `asyncio.to_thread()` | Memory-hard hashing without stalling the event loop |
| **Packet Monitoring** | **C++ `libpcap` / eBPF** (extending `native/replay/` to live capture; sim fallback locally) | Handles high PPS without Python PyShark wrapper drops |
| **Face & Eye Tracking** | **Client-side MediaPipe + WebGazer.js in Web Worker (`OffscreenCanvas`, WebGPU/WASM)** | Zero server GPU/bandwidth cost; batched JSON metrics every 5–10 s |
| **Voice & Bot Comms** | **LiveKit SFU** (group/spectator voice) / P2P+TURN (1-on-1) + **Telegram Webhooks** | `O(N)` group voice scaling; event-driven bot (no polling waste) |
| **Load, Orchestration & IaC** | **k6** (Go) + **Docker Compose** (local parity) + **EKS (Kubernetes)** + **Terraform** | High-VU load gen, CPU-pinned node pools (API vs Stockfish), reproducible IaC |

*(Explicitly **not** in this stack: **Celery**, **ChromaDB**, **Neo4j**, server-side OpenCV video processing, and JVM Kafka.)*

### Wave Execution Roadmap

| Wave | Scope |
|---|---|
| **Wave 0** *(current)* | Core CI (`ci-core.yml`, Node 24 actions), `README.md` truth-up, `docs/design/wave0-plan.md`, `llm_input_guard` fix, FastAPI `lifespan`, UTC datetimes, MongoDB index fix, rooms snapshot deep-copy, Part A `DEFECT-5`, Part C hardening |
| **Wave 1** | `FaceScoreRecord` DB persistence + **PostgreSQL 17** migration prep + **Redis** (FEN cache, JTI TTL, IP ban SET, live room state + WS Pub/Sub) + **Redis Streams / Redpanda** queue abstraction |
| **Wave 3** | **Gemini Flash streaming** multi-agent pipeline (4 agents) + **Qdrant** RAG (local fallback for tests) + Redis response cache + Postgres **opening-tree + blunder schema** (`ltree`/recursive CTE) + frontend coaching UI |
| **Wave 5** | `Dockerfile.backend` (`uvloop`/`httptools`), `Dockerfile.frontend`, root **`docker-compose.yml`** (Postgres 17, PgBouncer, Redis, Qdrant, Redpanda, Stockfish worker, optional Mongo) + Prometheus `/metrics` |
| **Wave 2** | **Admin TOTP 2FA** (`pyotp` + backup codes + lockout), **`Argon2id`** off-loop, `TRUSTED_PROXIES` + fail-closed firewall, live C++ `libpcap` path |
| **Wave 4** | **MediaPipe + WebGazer.js** in Web Worker + `face_analysis/` + `stream_manager/` (3-tier degradation) + calibration/heatmap UI + blunder correlation |
| **Wave 7** | Recent Lichess month `150k–250k+` `depth=12` model + **in-process `pybind11`/`ctypes` binding** for `CMW1` + same-CPU ORT benchmark + optional `CMW2`/INT8 |
| **Wave 8** | **`simulation/`** (`k6` load tests for REST, `/analysis/nn`, WS), **`k8s/`** manifests (API & Stockfish node pools, HPA), **`aws/`** Terraform (VPC, **EKS**, RDS Postgres 17, ElastiCache Redis, S3, IAM) |
| **Wave 6** | **Telegram Bot** webhook router + **LiveKit SFU / WebRTC** voice signaling & blindfold voice commands |

## LOCAL SETUP (TESTED ON WINDOWS / PYTHON 3.14)

`docker-compose.yml` does **not** exist yet (Wave 5). Use a local Python virtual environment and Node.js.

### 1. Python environment & dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r security\admin_panel\requirements.txt -r security\complete\requirements.txt
```
`backend/requirements.txt` pins prebuilt Windows wheels compatible with Python 3.14 (`pydantic[email]==2.12.5`, `pydantic-settings==2.14.1`, `pymongo==4.17.0`, `motor==3.7.1`) and includes `python-chess`, `cryptography`, `psutil`, and test tools (`pytest`, `pytest-asyncio`, `httpx`).

### 2. Frontend dependencies, typecheck & build
```powershell
cd frontend
npm ci
npx tsc --noEmit
npm run build
cd ..
```

### 3. Environment variables
Copy `.env.example` to `.env` (never commit `.env`) and fill in the **required** variables:

| Variable | Required By | Purpose |
|---|---|---|
| `JWT_SECRET` (or `SECRET_KEY`) | `backend/services/auth_service.py` | Signs/verifies backend JWT access & refresh tokens (startup raises `RuntimeError` if missing). |
| `ADMIN_PASSWORD` | `security/admin_panel/auth.py` (and transitively `backend/main.py` via `support_tickets.py`) | Admin panel login password (startup raises `RuntimeError` if missing). |
| `ADMIN_JWT_SECRET` | `security/admin_panel/auth.py` (and transitively `backend/main.py`) | Signs/verifies admin panel JWTs (startup raises `RuntimeError` if missing). |

Common optional variables (see `.env.example`): `ADMIN_USERNAME`, `ADMIN_IP_WHITELIST`, `ADMIN_PORT`, `POSTGRES_URL` / `DATABASE_URL` (defaults to `sqlite:///./data/caissaminds.db`), `MONGODB_URL`, `SKIP_MONGO_STARTUP=true`, `CORS_ORIGINS`, `STOCKFISH_PATH`, `LC0_PATH`, `LC0_WEIGHTS_PATH`, `REPLAY_ENGINE`, `NN_EVAL_ENABLED`, `NN_MODEL_PATH`, `SUPPORT_TICKET_MASTER_KEY`, `SUPPORT_TICKET_KEY_PATH`, `SECURITY_DB_PATH`, `FORENSICS_DIR`.

### 4. Stockfish binary (optional)
`bin/stockfish.exe` (~100 MB) is excluded from git to stay below GitHub's 100 MB file limit.
- Without it, the backend falls back gracefully, and **4 Stockfish tests in `tests/phase4/test_stockfish_client.py` are skipped** (5 total skips including LCZero).
- Download from https://stockfishchess.org/download/ and place at `bin/stockfish.exe` or set `STOCKFISH_PATH` in `.env`.

### 5. Running the services locally
```powershell
# Main backend (port 8000)
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# Isolated Admin Panel (port 9000)
.\.venv\Scripts\python.exe -m uvicorn security.admin_panel.main:app --host 127.0.0.1 --port 9000

# Support Portal (port 9001)
.\.venv\Scripts\python.exe -m uvicorn security.support_panel.main:app --host 127.0.0.1 --port 9001

# Detached Crypto Lab (port 8765)
.\.venv\Scripts\python.exe -m security.complete.app

# Frontend dev server (port 3000)
cd frontend; npm run dev
```

### 6. Running tests (`249` Python tests + `2` C++ CTest executables)
```powershell
.\.venv\Scripts\python.exe -m pytest tests/
.\.venv\Scripts\python.exe -m pytest security/complete/tests/
cd frontend; npx tsc --noEmit; npm run build
```
CI workflows under `.github/workflows/`:
- **`ci-core.yml`:** Backend/HTML/engine/security `pytest`, Crypto Lab tests, features-off smoke probe, frontend `tsc` + Vite build.
- **`ci-replay.yml`:** Part A C++ Release + ASan/UBSan + Python parity.
- **`ci-ml.yml`:** Part B ML suite (`21 passed` on Ubuntu Python 3.12).
- **`ci-inference.yml`:** Part C C++ Release + ASan/UBSan + Python parity.

### Before you push
```powershell
.\.venv\Scripts\python.exe scripts\ci\prepush.py
```
This checks the last **commit** (not uncommitted changes) in a clean temporary copy, so your `.env` and databases are never used. It runs the core and security tests, type check, build, built-site check, frontend unit tests, design rules and browser checks, prints a summary, and exits with 1 if anything fails. Ports 3000 and 8000 must be free. The first run downloads the packages and a Chromium for Playwright.

Single checks, with the same commands GitHub uses:

| Check | Command |
|---|---|
| Design rules | `python scripts/ci/check_design_rules.py` (pages still to convert are listed in the script) |
| Frontend unit tests | `npm test` in `frontend` |
| Browser checks | `npm run build`, then `npm run test:browser` in `frontend` (set `PYTHON` to your virtual environment's Python) |

To run it on every push, you can add a Git `pre-push` hook that calls the script. None is installed, because a hook applies to every worktree of this repository. The database migrations on Postgres, the Docker Compose files and the Caddyfile are only checked on GitHub.

## PERFORMANCE & ML EXTENSIONS (PARTS A, B, C)

Added behind optional feature flags — the backend starts and passes tests with every flag off (`REPLAY_ENGINE=python`, `NN_EVAL_ENABLED=false`). Design docs live in `docs/design/`, test reports in `docs/tests/`, and shared contracts in `docs/design/contracts.md`.

### Part A — C++17 Offline TCP Replay Detector (`native/replay/`)
- Ethernet/IPv4/TCP offline `.pcap` analyzer (CMake, `libpcap`, OpenSSL EVP SHA-256), skipping IPv4 fragments and non-TCP/empty/malformed packets with bounds checks on every length.
- Matches `security/anomaly/replay_attack_detector.py` (`std::list` + `std::unordered_map`, strict `>` expiry, FIFO full-table eviction before lookup, no refresh on replay match, raw-bytes SHA-256 via `check_bytes()`), adding byte-compare collision protection up to `4096` bytes per entry (`replay_digest_only` for oversized payloads).
- Wired behind `REPLAY_ENGINE=cpp` in `security/anomaly/offline_replay.py` (default `python`, automatic fallback with warning on missing binary/error). Wave 0 also adds big-endian & nanosecond `.pcap` parsing (`DEFECT-5`).
- Build & test (Linux / WSL2 Ubuntu):
  ```bash
  cmake -S native/replay -B native/replay/build -DCMAKE_BUILD_TYPE=Release
  cmake --build native/replay/build --parallel
  ctest --test-dir native/replay/build --output-on-failure
  ```

### Part B — PyTorch Chess Position Evaluator (`ml/`)
- Lichess Open Database standard rated games (`2013-01`, **CC0 1.0**, `17,761,302` B, SHA-256 `aa40b367...1635`, tracked metadata in `ml/data_card.md`; datasets & weights gitignored under `ml/data/`).
- Side-to-move `780`-dim encoding (`768` piece-square + `4` castling + `8` legal-only en passant), mate → `±10000 cp`, clipped `[-1500, 1500]`, scaled `y = tanh(cp / 400.0) ∈ [-1, 1]`, split by game ID with cross-split canonical FEN deduplication.
- Untouched test results (`50,000` `depth=12` positions, `8,451` unique games, `train=40,032 / val=5,027 / test=4,941`, `best_val_mse=0.173762` at epoch 6):

| Model | MAE ↓ | RMSE ↓ | Sign Accuracy ↑ | Spearman ↑ |
|---|---:|---:|---:|---:|
| Material baseline | 0.317701 | 0.452473 | 0.518721 | 0.750072 |
| Linear baseline | 0.354609 | 0.459113 | 0.780814 | 0.756544 |
| **`ChessEvalMLP` (`780->256->32->1`)** | **0.294142** | **0.423748** | **0.787492** | **0.775897** |

- Experimental endpoint: `GET /analysis/nn?fen=...` behind `NN_EVAL_ENABLED=true` and `NN_MODEL_PATH` (`503` when off/missing/corrupt, `422` invalid FEN, `120/min` rate limit, lazy `onnxruntime` import).
- ML dependencies live in separate `requirements-ml.txt` (`torch`, `onnx`, `onnxscript`, `onnxruntime`, `scipy`, `scikit-learn`, `zstandard`).

### Part C — C++17 MLP Inference (`native/inference/`)
- Loads Part B's `CMW1` binary weights (`832,804` B, rejecting bad magic/version/dims/activation/size/non-zero `reserved`/`NaN`/`Inf`) and rejects non-binary dense inputs (`0`/`1` only, exit `2`).
- Three backends with identical Release (`-O3`) flags (`scalar`, `sparse` initialized from `b1` over transposed `W1_T`, and runtime-dispatched `avx2`+FMA using unaligned `_mm256_loadu_ps` with fallback to `sparse`).
- **Real 1,000-position parity** (Part B 50k `depth=12` `eval_model.cmw` vs PyTorch): max abs diff **`3.870e-07`** (`scalar`/`sparse`), **`3.573e-07`** (`avx2`).
- **Inference-only benchmark (`cm_bench`, WSL2 Ubuntu, GCC `15.2.0`, 12th Gen Intel i7-12650H, warm-up=`1`, runs=`5`, zero JSON parsing/spawn):**

| Backend | Median (µs/pos) | p95 (µs/pos) | Speedup vs `scalar` |
|---|---:|---:|---:|
| `scalar` *(GCC auto-vec 16-B SSE2)* | `122.5–124.3` | `123.2–133.6` | `1.0x` |
| `sparse` *(starts from `b1`, `W1_T`)* | `5.54–5.77` | `5.64–5.90` | **`21–22x`** |
| `avx2` *(AVX2+FMA, `loadu`)* | **`1.14–1.26`** | `1.29–1.31` | **`97–109x`** |

- Build & test (Linux / WSL2 Ubuntu):
  ```bash
  cmake -S native/inference -B native/inference/build -DCMAKE_BUILD_TYPE=Release
  cmake --build native/inference/build --parallel
  ctest --test-dir native/inference/build --output-on-failure
  ```
- *(Local ONNX Runtime latency benchmark scheduled for Wave 7 once `onnx` is installed in a matching Python env.)*

## PROJECT STRUCTURE (EXISTING DIRECTORIES)

```text
CaissaMind/
├── .github/workflows/       # ci-core.yml, ci-replay.yml, ci-ml.yml, ci-inference.yml
├── admin/                   # Admin Panel HTML/JS UI assets (port 9000)
├── backend/                 # FastAPI backend (port 8000), chess_engine, models, routers, services
├── cli_inspect.py           # CLI inspector for SQLite security events & XML reports
├── demo_security_features.py# Standalone security demo script
├── docs/                    # Design notes/contracts (docs/design/) and test reports (docs/tests/)
├── frontend/                # HTML/Tailwind & TypeScript Vite app (port 3000)
├── ml/                      # PyTorch evaluator, Stockfish labelling, CMW1/ONNX export, ORT runtime
├── native/                  # C++17 extensions: replay/ (Part A) and inference/ (Part C)
├── security/                # Anomaly detectors, monitor, admin_panel, support_panel, complete/ lab
├── support/                 # Support Portal static UI assets (port 9001)
└── tests/                   # Pytest suites (phase1, phase3, phase4, phase9, ml, native)
```

*(Runtime folders such as `bin/`, `data/`, `ml/data/`, `.venv/`, `frontend/node_modules/`, and `frontend/dist/` are gitignored. Planned folders `aws/`, `k8s/`, and `simulation/` do not exist yet.)*

## TECH STACK (CURRENTLY IN USE)

| Category | Technology |
|---|---|
| **Frontend** | HTML, Tailwind CSS (CDN), TypeScript, Vite, `chessground`, `chess.js` |
| **Backend** | Python 3.14, FastAPI, SQLAlchemy, SlowAPI, `passlib` (`pbkdf2_sha256`), `python-jose` (Bearer JWT) |
| **Chess** | `python-chess`, Stockfish (external binary), Maia/LCZero/Syzygy/Opening DB adapters |
| **Databases** | SQLite fallback default; PostgreSQL (`psycopg2-binary`) & MongoDB (`motor`/`pymongo`) optional |
| **Security** | `cryptography` (AES-256-GCM, ECDSA P-256, SHA-256), `psutil`, packet simulator & PCAP/XML/SQLite exporter; optional `tshark`/PyShark |

## ISL SECURITY COMPLIANCE

| ISL Topic | Implementation |
|---|---|
| **Access Control** | `backend/routers/auth.py` (Bearer JWT + JTI revocation), `coaching.py` / `games.py` / `puzzles.py` ownership checks, `security/admin_panel/auth.py` (IP whitelist + required env password + JWT) |
| **Network Security** | `security/monitor.py` (simulation fallback without `tshark`), `security/anomaly/port_scan_detector.py`, `security/anomaly/pcap_exporter.py`, `native/replay/` |
| **Application Security** | `security/anomaly/brute_force_detector.py`, `security/anomaly/replay_attack_detector.py`, `backend/limiter.py` (SlowAPI), HTTP security headers middleware, `backend/middleware/llm_input_guard.py` |
| **Data Protection** | `backend/services/auth_service.py` (`pbkdf2_sha256` hashing, Bearer JWT), `security/complete/crypto_core.py` (AES-256-GCM, ECDSA P-256, SHA-256) |

## CONTRIBUTING

This is an academic project. Not open for external contributions.
