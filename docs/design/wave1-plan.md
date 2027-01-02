# Wave 1 Design Note — Persistence, Redis Hot State & Async Queue

- **Branch:** `wave1/persistence-redis-queue` (from `origin/main` `951edc5`)
- **Goal:** Eliminate Wave 0's identified hot-path bottlenecks (stub `face_scores`, unbounded in-memory JTI revocation, per-request SQLite IP ban lookup, uncached FEN evals, single-process room dicts) and introduce the **Redis Streams / Redpanda** async queue abstraction while keeping **100% safe fallbacks** when external services are offline.

## Components

1. **Face Score Persistence (`backend/models/face_score.py`, `backend/routers/face_scores.py`)**
   - `FaceScoreRecord` table (`face_scores`): `id`, `user_id` (FK `users.id`), `game_id` (`String(64)` nullable, indexed), `blink_rate`, `stress_score`, `focus_score`, `client_timestamp`, `recorded_at`.
   - `FaceScoreIngestRequest` uses `extra="forbid"` so raw frame/video/image fields are rejected with `422`.
   - If `gameId` is numeric and references a `Game` row owned by another user, `POST /face-scores` returns `403`.
   - `GET /face-scores?gameId=...&limit=100` returns strictly the authenticated user's persisted records + summary averages.

2. **Redis State Layer (`backend/database/redis_client.py`)**
   - Lazy client activated only when `REDIS_URL` is set (default empty/disabled for zero-latency local/CI tests without hanging on a dead `localhost:6379`).
   - Short socket timeouts (`0.5s`) and graceful fallback to thread-safe, **TTL-pruned** in-memory structures.
   - Helpers: `cache_get_json`, `cache_set_json`, `revoke_key_with_ttl`, `is_key_revoked`, `ip_ban_cache_check`, `ip_ban_cache_set`, `ip_ban_cache_invalidate`, `publish_json`, `redis_xadd`.

3. **Hot-Path Wiring**
   - `backend/services/auth_service.py`: `revoke_jti(jti, ttl_seconds)` + `is_jti_revoked(jti)` backed by Redis with TTL-pruned in-memory fallback.
   - `backend/main.py` (`banned_ip_firewall_middleware`): checks fast Redis `SET` (`security:banned_ips`) before SQLite `BannedIPStore`, with write-through invalidation hook called by `BannedIPStore.ban_ip()` / `unban_ip()`.
   - `backend/routers/analysis.py`: canonical-FEN cache (`fen_eval:*`, first 4 FEN fields for transpositions, TTL `3600s`) for `/analysis/engine` and `/analysis/nn`.
   - `backend/routers/rooms.py`: Redis-backed live room snapshot cache (`room:{id}`, `room_code:{code}`) + best-effort Redis Pub/Sub broadcast (`room_events:{id}`).

4. **Async Job Queue (`backend/services/job_queue.py`)**
   - Selected via `QUEUE_BACKEND=inmemory|redis_streams|kafka` (default `inmemory`).
   - `kafka` backend targets **Redpanda** (Kafka-wire-compatible, zero JVM GC) using `KAFKA_BOOTSTRAP_SERVERS` and lazy client import so startup never breaks when off.
   - `redis_streams` backend writes to `caissaminds:jobs` via `XADD`.
