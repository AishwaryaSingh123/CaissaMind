# Wave 5 Design Note — Containerization & Observability

- **Branch:** `wave5/docker-observability` (from `origin/main` `994ac82`)
- **Goal:** Provide a reproducible, non-root, performance-tuned **`docker compose up --build`** stack (FastAPI with `uvloop` + `httptools`, multi-stage Vite→Nginx frontend, PostgreSQL 17, Redis 7, Qdrant, isolated Admin Panel + Support Portal, optional Redpanda/PgBouncer/Mongo profiles), lightweight Prometheus `/metrics`, and an end-to-end **`ci-wave5.yml`** Compose health smoke test.

## Services & Ports

| Service | Port | Notes |
| --- | ---: | --- |
| `frontend` | `3000` (`-> 80`) | Multi-stage `node:22-alpine` → `nginx:1.27-alpine`, proxies `/api/` & WS `/api/rooms/ws/` to `backend:8000` |
| `backend` | `8000` | `python:3.12-slim`, non-root user, `uvicorn --loop uvloop --http httptools`, `/health` + opt-in `/metrics` |
| `admin_panel` | `9000` | Isolated `security/Dockerfile.security` (`admin/` copied for `/ui/dashboard.html`), `/admin/health` |
| `support_panel` | `9001` | Compatibility redirect service sharing backend image |
| `postgres` | `5432` | `postgres:17-alpine`, persistent volume, healthcheck |
| `redis` | `6379` | `redis:7-alpine` with AOF persistence, healthcheck |
| `qdrant` | `6333` | `qdrant/qdrant:latest`, persistent volume |
| `redpanda` *(profile: `streaming`)* | `9092` | Zero-JVM-GC Kafka-compatible event broker |
| `pgbouncer` *(profile: `pool`)* | `6432` | Transaction-mode connection pooler in front of Postgres 17 |
| `mongodb` *(profile: `mongo`)* | `27017` | Optional legacy room snapshot archive |

## Security Notes
- Zero default secrets inside `docker-compose.yml` — required secrets (`JWT_SECRET`, `ADMIN_PASSWORD`, `ADMIN_JWT_SECRET`, `POSTGRES_PASSWORD`) use `${VAR:?...}` fail-fast substitution from `.env`.
- `/metrics` is opt-in behind `METRICS_ENABLED=true` (returns `404` when off so production deployments explicitly place it behind internal networking).
