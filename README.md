# CaissaMinds

![Python](https://img.shields.io/badge/Python-3.14-3776AB?style=for-the-badge&logo=python&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-007ACC?style=for-the-badge&logo=typescript&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)

*Your personal, AI-powered chess coaching application — currently a local full-stack chess, engine-adapter, and security-monitoring build.*

## WHAT IS CAISSAMINDS

CaissaMinds is an academic chess coaching and security-learning application combining:
- An HTML/Tailwind/TypeScript frontend using `chess.js` and `chessground`.
- A FastAPI backend supporting authentication, Chess.com/Lichess/PGN game imports, live rooms (REST + WebSocket), puzzles, blind-spot storage, and multi-engine adapters.
- An isolated security monitoring suite (anomaly detectors, PCAP/XML/SQLite export, Admin Panel on port `9000`, Support Portal on port `9001`, and a detached Crypto Lab on port `8765`).

Features such as Gemini multi-agent RAG coaching, live MediaPipe/WebGazer tracking, Telegram bot integration, WebRTC voice, Docker Compose, Kubernetes, and AWS deployment are **not yet implemented**.

## CURRENT BUILD STATUS

| Phase | What | Status |
|---|---|---|
| Phase 1 | HTML + Tailwind CSS (Static Frontend) | Implemented (`frontend/*.html`, `admin/*.html`, `support/*.html`) |
| Phase 2 | TypeScript Interactive Frontend | Implemented (`npx tsc --noEmit` passes with 0 errors) |
| Phase 3 | Core Backend (FastAPI, Auth, Games, Rooms, Puzzles, Blind Spots) | Implemented (SQLite fallback by default; MongoDB/Redis optional) |
| Phase 4 | Chess Engine Adapters (Stockfish, Maia, LCZero, Syzygy, Opening DB, SAN Validator) | Implemented (falls back when external engines/binaries are offline) |
| Phase 5–8 | Gemini AI Agents, RAG, Telegram/Voice, Live Eye & Face Tracking | Planned / stubs only |
| Phase 9 | Security Module (Anomaly Detectors, PCAP Export, Admin Panel, Support Portal, Crypto Lab) | Implemented (PyShark falls back to simulation without `tshark`; TOTP 2FA not enabled) |
| Phase 10–12 | Docker Compose, Kubernetes, Load Simulation, AWS Terraform | Planned (only `security/Dockerfile.security` exists) |

## FEATURES

### WORKING
- **Frontend UI & Chessboard:** Multi-page HTML + Tailwind CSS + TypeScript frontend (`frontend/`) with `chessground` board rendering and `chess.js` move validation (`npx tsc --noEmit` clean).
- **Game Detail Auth (`GET /games/{game_id}`):** Protected by `get_current_user` (strict Bearer JWT; no dev-user fallback) and ownership check (`403` for another user's game).
- **Admin Panel Ban Routes:** All 6 `/admin/banned/*` endpoints enforce both `require_ip_whitelist` and `require_admin_auth`.
- **Auth & Access Control:** `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, and `POST /auth/refresh` in `backend/routers/auth.py` and `backend/services/auth_service.py`. Passwords are hashed with **`pbkdf2_sha256`** via `passlib` (not `bcrypt`). Sessions use **Bearer JWT tokens returned in JSON** (no cookies are set) with in-memory JTI revocation on logout. Missing or invalid tokens always return `401` regardless of `APP_ENV`.
- **Games, Rooms & Puzzles:** Chess.com/Lichess import, PGN upload, room create/join/leave/settings + WebSocket (`/rooms/ws/{room_id}`), targeted and daily official puzzles (`backend/routers/games.py`, `rooms.py`, `puzzles.py`).
- **Blind Spot Lookup (Per-User):** `GET /coaching/blindspots/{user_id}` enforces Bearer authentication and returns `403` when requesting another user's ID (`backend/routers/coaching.py`).
- **Chess Engine Layer:** Multi-engine router, Stockfish UCI client, Maia/LCZero adapters, Syzygy tablebase client, opening explorer client, PGN parser, SAN validator, and consensus helper (`backend/chess_engine/`).
- **Security Monitoring & Crypto Lab:** Brute-force, replay-attack, and port-scan detectors, IP fingerprinting, packet simulator, PCAP/XML/SQLite exporter (`security/anomaly/`), isolated monitor (`security/monitor.py`, simulation fallback if `tshark` is unavailable), and detached Crypto Lab on port `8765` (`security/complete/`, 5/5 tests pass).

### PARTLY WORKING / STUBS
- **Face & Eye Tracking:** `frontend/src/eye_tracking/EyeTrackingController.ts` checks for global `window.TobiiSDK` / `window.webgazer` hooks without WebGazer or MediaPipe npm dependencies in `frontend/package.json`. `backend/routers/face_scores.py` accepts `POST /face-scores` with auth and rate limiting, but **does not persist scores** to a database.
- **LLM Guard Middleware:** `backend/middleware/llm_input_guard.py` and `llm_output_validator.py` exist, but no Gemini or Ollama coaching agent pipeline is wired to them.
- **Admin Panel (Port `9000`) & Support Portal (Port `9001`):** Password + IP-whitelist + JWT authentication (`security/admin_panel/auth.py`), live logs, bans, forensics capture, traffic metrics, server-managed-key encrypted support tickets (**not** end-to-end encrypted; protected by `SUPPORT_TICKET_MASTER_KEY` or local `./data/support_ticket_master.key`), and crypto performance reports. On hosts where `psutil.net_connections()` raises `RuntimeError`, `/admin/forensics/capture` reports `network_connections_status: "unavailable"` (`null`) and `/admin/traffic` returns HTTP `503`. TOTP 2FA is **not** enabled. The detached Crypto Lab (`security/complete/`, port `8765`) remains a separate passphrase-based browser demo.
- **Databases:** PostgreSQL URL (`POSTGRES_URL` / `DATABASE_URL`) falls back to local SQLite (`./data/caissaminds.db`) when unset (`backend/database/postgres.py`). MongoDB (`MONGODB_URL`) is optional at startup (`SKIP_MONGO_STARTUP=true`). Redis (`backend/database/redis_client.py`) is not wired into live caching.

### FEATURES TO BE ADDED
- **Gemini Multi-Agent Coaching & RAG:** Wire `backend/middleware/llm_input_guard.py` and `llm_output_validator.py` into a live Gemini/Ollama coaching pipeline (currently config/types only).
- **Face & Eye Tracking Persistence:** Persist scores in `backend/routers/face_scores.py`, install/integrate WebGazer and MediaPipe libraries in `frontend/`, and add `stream_manager/` + `face_analysis/` modules.
- **Admin TOTP 2FA:** Implement `pyotp`/TOTP verification for the isolated Admin Panel (currently password + IP whitelist only).
- **Communication & Bot Integrations:** Telegram bot webhook router and WebRTC voice coaching.
- **Redis & Kafka Integration:** Wire live game state caching (Redis) and async post-game analysis queue (Kafka).
- **Containerization, Load Testing & Cloud:** Add `docker-compose.yml`, backend/frontend Dockerfiles, `k8s/` manifests, `simulation/` load tests, and `aws/` Terraform configs.

## LOCAL SETUP (TESTED ON WINDOWS / PYTHON 3.14)

`docker-compose.yml` does **not** exist yet. Use a local Python virtual environment and Node.js.

### 1. Python environment & dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r security\admin_panel\requirements.txt -r security\complete\requirements.txt
```
`backend/requirements.txt` pins prebuilt Windows wheels compatible with Python 3.14 (`pydantic[email]==2.12.5`, `pydantic-settings==2.14.1`, `pymongo==4.17.0`, `motor==3.7.1`) and includes `python-chess`, `cryptography`, `psutil`, and test tools (`pytest`, `pytest-asyncio`, `httpx`).

### 2. Frontend dependencies & typecheck
```powershell
cd frontend
npm ci
npx tsc --noEmit
cd ..
```

### 3. Environment variables
Copy `.env.example` to `.env` (never commit `.env`) and fill in at least the **required** variables:

| Variable | Required By | Purpose |
|---|---|---|
| `JWT_SECRET` (or `SECRET_KEY`) | `backend/services/auth_service.py` | Signs/verifies backend JWT access & refresh tokens (startup raises `RuntimeError` if missing). |
| `ADMIN_PASSWORD` | `security/admin_panel/auth.py` (and transitively `backend/main.py` via `support_tickets.py`) | Admin panel login password (startup raises `RuntimeError` if missing). |
| `ADMIN_JWT_SECRET` | `security/admin_panel/auth.py` (and transitively `backend/main.py`) | Signs/verifies admin panel JWTs (startup raises `RuntimeError` if missing). |

Both `backend/` and `security/admin_panel/auth.py` load `.env` via `python-dotenv`.

Common optional variables (see `.env.example` for the full list):
- `ADMIN_USERNAME` (default: `admin`), `ADMIN_IP_WHITELIST` (default: `127.0.0.1,::1,localhost`), `ADMIN_PORT` (default: `9000`)
- `POSTGRES_URL` / `DATABASE_URL` (defaults to `sqlite:///./data/caissaminds.db`)
- `MONGODB_URL`, `SKIP_MONGO_STARTUP=true`
- `CORS_ORIGINS`, `STOCKFISH_PATH`, `LC0_PATH`, `LC0_WEIGHTS_PATH`
- `SUPPORT_TICKET_MASTER_KEY`, `SUPPORT_TICKET_KEY_PATH`, `SECURITY_DB_PATH`, `FORENSICS_DIR`

### 4. Stockfish binary (optional)
`bin/stockfish.exe` (~100 MB) is excluded from git to stay below GitHub's 100 MB file limit.
- Without the Stockfish binary, the backend falls back gracefully, and **4 Stockfish tests in `tests/phase4/test_stockfish_client.py` are skipped**.
- To enable full local Stockfish analysis and those 4 tests:
  1. Download Stockfish for Windows from https://stockfishchess.org/download/ and extract the executable.
  2. Either place it at `bin/stockfish.exe` **or** set `STOCKFISH_PATH` in `.env` to the executable's path.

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

### 6. Running tests
```powershell
.\.venv\Scripts\python.exe -m pytest tests/
.\.venv\Scripts\python.exe -m pytest security/complete/tests/
cd frontend; npx tsc --noEmit
```
Without Stockfish installed, `tests/phase4/test_stockfish_client.py` skips 4 tests (5 total skips including LCZero when `lc0` is absent).

## PERFORMANCE & ML EXTENSIONS (PARTS A, B, C)

Added behind optional feature flags — the backend starts and passes tests with every flag off (`REPLAY_ENGINE=python`, `NN_EVAL_ENABLED=false`). Design docs live in `docs/design/`, test reports in `docs/tests/`, and shared contracts in `docs/design/contracts.md`.

### Part A — C++17 Offline TCP Replay Detector (`native/replay/`)
- Ethernet/IPv4/TCP offline `.pcap` analyzer (CMake, `libpcap`, OpenSSL EVP SHA-256), skipping IPv4 fragments and non-TCP/empty/malformed packets with bounds checks on every length.
- Matches `security/anomaly/replay_attack_detector.py` (`std::list` + `std::unordered_map`, strict `>` expiry, FIFO full-table eviction before lookup, no refresh on replay match, raw-bytes SHA-256 via `check_bytes()`), adding byte-compare collision protection up to `4096` bytes per entry (`replay_digest_only` for oversized payloads).
- Wired behind `REPLAY_ENGINE=cpp` in `security/anomaly/offline_replay.py` (default `python`, automatic fallback with warning on missing binary/error).
- Build & test (Linux / WSL2 Ubuntu):
  ```bash
  cmake -S native/replay -B native/replay/build -DCMAKE_BUILD_TYPE=Release
  cmake --build native/replay/build --parallel
  ctest --test-dir native/replay/build --output-on-failure
  ```
- CI: `.github/workflows/ci-replay.yml` (Release + ASan/UBSan + Python parity & integration).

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
- CI: `.github/workflows/ci-ml.yml` (`21 passed` on Ubuntu Python 3.12).

### Part C — C++17 MLP Inference (`native/inference/`)
- Loads Part B's `CMW1` binary weights (`832,804` B, rejecting bad magic/version/dims/activation/size/`NaN`/`Inf`) and rejects non-binary dense inputs (`0`/`1` only, exit `2`).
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
- CI: `.github/workflows/ci-inference.yml`. *(Local ONNX Runtime latency benchmark was not run due to `onnx` not being installed in Windows Python 3.14.)*

## PROJECT STRUCTURE (EXISTING DIRECTORIES)

```text
CaissaMind/
├── .github/workflows/  # CI workflows (ci-replay.yml, ci-ml.yml, ci-inference.yml)
├── admin/              # Admin Panel HTML/JS UI assets (served on port 9000)
├── backend/            # FastAPI backend (port 8000), chess_engine adapters, models, routers, services
├── docs/               # Shared contracts & designs (docs/design/) and test reports (docs/tests/)
├── frontend/           # HTML/Tailwind & TypeScript frontend (port 3000)
├── ml/                 # PyTorch evaluator, Stockfish labelling, CMW1/ONNX export, lazy ORT runtime, data_card.md
├── native/             # C++17 extensions: replay/ (Part A) and inference/ (Part C)
├── security/           # Anomaly detectors, monitor, isolated admin_panel, support_panel, standalone complete/ lab
├── support/            # Support Portal static UI assets (served on port 9001)
└── tests/              # Pytest suites (phase1, phase3, phase4, phase9, ml, native)
```

*(Runtime folders such as `bin/`, `data/`, `ml/data/`, `.venv/`, `frontend/node_modules/`, and `frontend/dist/` are gitignored. Planned folders `aws/`, `k8s/`, and `simulation/` do not exist yet.)*

## TECH STACK (IN USE)

| Category | Technology |
|---|---|
| **Frontend** | HTML, Tailwind CSS (CDN), TypeScript, Vite, `chessground`, `chess.js` |
| **Backend** | Python 3.14, FastAPI, SQLAlchemy, SlowAPI, `passlib` (`pbkdf2_sha256`), `python-jose` (Bearer JWT) |
| **Chess** | `python-chess`, Stockfish (external binary), Maia/LCZero/Syzygy/Opening DB HTTP & UCI adapters |
| **Databases** | SQLite fallback by default; PostgreSQL (`psycopg2-binary`) & MongoDB (`motor`/`pymongo`) optional |
| **Security** | `cryptography` (AES-256-GCM, ECDSA P-256, SHA-256), `psutil`, packet simulator & PCAP/XML/SQLite exporter; optional `tshark`/PyShark |

## ISL SECURITY COMPLIANCE

| ISL Topic | Implementation |
|---|---|
| **Access Control** | `backend/routers/auth.py` (Bearer JWT auth + JTI revocation), `backend/routers/coaching.py` / `games.py` (`/user/{user_id}`) / `puzzles.py` (`/targeted`) ownership checks, `security/admin_panel/auth.py` (IP whitelist + required env password + JWT) |
| **Network Security** | `security/monitor.py` (simulation fallback when `tshark` is absent), `security/anomaly/port_scan_detector.py`, `security/anomaly/pcap_exporter.py` |
| **Application Security** | `security/anomaly/brute_force_detector.py`, `security/anomaly/replay_attack_detector.py`, `backend/limiter.py` (SlowAPI), HTTP security headers middleware in `backend/main.py` and `security/admin_panel/main.py` |
| **Data Protection** | `backend/services/auth_service.py` (`pbkdf2_sha256` password hashing, Bearer JWT tokens), `security/complete/crypto_core.py` (AES-256-GCM, ECDSA P-256, SHA-256) |

## CONTRIBUTING

This is an academic project. Not open for external contributions.
