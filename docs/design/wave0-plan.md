# Wave 0 Design & Performance-First Integration Plan

- **Branch:** `wave0/ci-hygiene-readme` (branched from `origin/main` `f53d555`, which includes `merge/integration` Parts A/B/C)
- **Goal:** Lock down CI for all existing features first, align `README.md` with reality + the locked-in **performance-first deployment stack**, and clear core hygiene/hardening items before Wave 1.

---

## 1. Wave 0 Checklist

1. **GitHub Actions CI baseline (created & verified first):**
   - Add `.github/workflows/ci-core.yml` covering `tests/phase1/`, `tests/phase3/`, `tests/phase4/`, `tests/phase9/`, `security/complete/tests/`, features-off startup smoke test (`GET /health == 200`, `GET /analysis/nn == 503`), and frontend `npm ci && npx tsc --noEmit && npm run build`.
   - Upgrade `actions/checkout@v5`, `actions/setup-python@v6`, `actions/setup-node@v6` (Node.js 24 runtime) and add `main` + `wave*/**` push triggers across `ci-replay.yml`, `ci-ml.yml`, and `ci-inference.yml`.
2. **`README.md` truth-up + locked-in performance stack:**
   - Document built-but-unmentioned items (`cli_inspect.py`, `demo_security_features.py`, `support_tickets.py`, exact route/test counts, frontend pages/modules, helper services, Admin Panel routers, known scaling caveats).
   - Document the locked-in performance-first target stack and Postgres opening-tree decision (no Neo4j, ChromaDB, or Celery).
3. **Backend hygiene fixes:**
   - `backend/middleware/llm_input_guard.py`: return `JSONResponse(status_code=400, ...)` instead of raising `HTTPException` inside `BaseHTTPMiddleware`; protect both `/coaching` & `/api/coaching` (and `/rag` & `/api/rag`).
   - `backend/main.py`: migrate `@on_event("startup")` to FastAPI `lifespan`.
   - `backend/database/mongodb.py`: fix index mismatch (`room_id` -> `roomId`) and close the ping `MongoClient`.
   - `backend/routers/rooms.py`: deep-copy mutable room snapshots before `asyncio.create_task(_persist_room_snapshot(...))`.
   - `security/`: replace deprecated `datetime.utcnow()` with `datetime.now(timezone.utc)`.
4. **Native hardening:**
   - Part A `DEFECT-5` (`security/anomaly/offline_replay.py`): support big-endian (`0xD4C3B2A1`) and nanosecond (`0xA1B23C4D`, `0x4D3CB2A1`) `.pcap` headers and log a warning before stopping on truncated mid-file packet records (preserving fallback contract tested by `test_truncated_packet_record_in_pcap`).
   - Part C (`native/inference/src/cm_inference.cpp`, `bench.cpp`): check `file_size == kExpectedFileSize` *before* allocating `raw`, reject non-zero header `reserved` field (offset `28`), and guard `std::stoi` in `bench.cpp`.

---

## 2. How to Incorporate the Performance-First Stack (Wave-by-Wave)

### Why This Stack
Optimizes for **production tail latency (p95/p99), horizontal scaling, and CPU/memory efficiency** with zero unnecessary runtimes:

1. **PostgreSQL 17 + PgBouncer** *(replaces SQLite in prod, drops MongoDB from hot path, and replaces Neo4j for opening trees)*
   - **Opening tree + blunders schema (Wave 3):**
     - `opening_nodes(id, position_fen, eco, name, path ltree, depth)` with `GIST(path)` + unique index on canonical `position_fen` (for transposition lookups!).
     - `opening_edges(parent_id, child_id, san, games_count, avg_eval_cp)` for exact DAG/transposition navigation (covering B-tree index on `(parent_id, games_count DESC)`).
     - `opening_blunders(node_id, user_id, blunder_move, best_move, eval_drop_cp, game_id)` indexed on `(user_id, node_id)`.
     - Covers both prefix trees (`ltree` `<@` in sub-ms) and transpositions (recursive CTEs over `opening_edges` with cycle guard) inside Postgres — **no Neo4j JVM cluster required**.
2. **Redis** *(Wave 1 — eliminates 3 current bottlenecks immediately)*
   - Hot live room/clock state + **Pub/Sub** for cross-pod WebSocket broadcast (replaces single-process `_active_rooms` / `_room_connections`).
   - Canonical-FEN eval cache (Stockfish + NN) and Gemini coaching response cache (Wave 3).
   - TTL-bounded JWT JTI revocation set (replaces unbounded `_revoked_jtis`).
   - IP ban `SET` (`<0.5 ms`, replaces per-request SQLite query in `banned_ip_firewall_middleware`).
3. **Redpanda + Redis Streams** *(Wave 1)*
   - **Redis Streams** for lightweight sub-ms async jobs (e.g., quick face-score aggregation, room cleanup).
   - **Redpanda** (Kafka-compatible C++, zero JVM GC pauses) behind `QUEUE_BACKEND=kafka` for durable, partitioned post-game Stockfish/NN batch analysis pipelines.
4. **Qdrant** *(Wave 3 RAG — replaces ChromaDB)*
   - Rust HNSW vector store with payload filtering (`user_id`, `archetype`, `motif`, `phase`).
   - Keep a tiny SQLite/NumPy cosine fallback behind `VECTOR_STORE=local` for unit tests and offline dev.
5. **Gemini Flash (streaming) + Redis Cache** *(Wave 3)*
   - Low TTFT streaming responses via SSE/WebSocket; cache deterministic opening/concept answers by `(fen_hash, archetype, depth)`.
   - All requests pass Wave 0's fixed `LLMInputGuard` + `LLMOutputValidator`.
6. **Dedicated Engine Pods: Warm Stockfish Pool + In-Process C++17 `CMW1` AVX2+FMA** *(Waves 1, 5, 7)*
   - Run **FastAPI + Uvicorn (`uvloop` + `httptools`)** purely for I/O.
   - Move Stockfish to a warm persistent UCI pool on CPU-pinned pods (never spawn per request).
   - Wrap Part C's `cm_inference` via `pybind11` or `ctypes` C-ABI shim in Wave 7 (eliminates subprocess/JSON overhead, unlocking the measured **`1.14–1.26 µs/pos`** directly inside Python workers).
7. **Security Hardening** *(Wave 2)*
   - Migrate password hashing to **`Argon2id`** executed off the event loop (`asyncio.to_thread()`), keeping transparent verify-and-rehash from `pbkdf2_sha256`.
   - Admin `pyotp` TOTP 2FA behind `ADMIN_TOTP_ENABLED`, backup codes, brute-force lockout.
   - Gate `X-Forwarded-For` behind `TRUSTED_PROXIES` env; default fail-closed firewall.
   - Plan live C++ `libpcap` / eBPF capture path (extending `native/replay/`) to replace slow Python PyShark wrapper under high PPS.
8. **Client-Side Sensors** *(Wave 4)*
   - **MediaPipe Tasks Vision + WebGazer.js** inside a **Web Worker (`OffscreenCanvas`)** — `0` server GPU/video cost, main-thread chessboard stays at 60 fps.
   - Batch aggregated metrics to Wave 1's persistent `POST /face-scores` every 5–10 s.
9. **Comms, Load Testing & Deployment** *(Waves 5, 6, 8)*
   - **Wave 5:** Multi-stage Dockerfiles (`uvloop`+`httptools`), root `docker-compose.yml` (Postgres 17, PgBouncer, Redis, Qdrant, Redpanda, Stockfish worker), Prometheus `/metrics`.
   - **Wave 6:** **LiveKit SFU** for multi-user voice coaching + **Telegram webhooks**.
   - **Wave 8:** **k6** (Go) load test suite, **EKS** manifests with separate node pools (API vs Stockfish workers) + HPA, and **Terraform** modules (VPC, EKS, RDS Postgres 17, ElastiCache Redis, S3, IAM).

---

## 3. Feature-Flag Safety Contract

Every production component remains **optional with safe local defaults** so fresh clones and CI pass with zero external servers:
- `DATABASE_URL` unset → SQLite fallback
- `REDIS_URL` unset → in-memory fallback
- `QUEUE_BACKEND=inmemory|redis_streams|kafka`
- `VECTOR_STORE=local|qdrant`
- `LLM_PROVIDER=disabled|gemini|ollama`
- `REPLAY_ENGINE=python|cpp`
- `NN_EVAL_ENABLED=false|true`
- `ADMIN_TOTP_ENABLED=false|true`
- `TELEGRAM_BOT_ENABLED=false|true`
