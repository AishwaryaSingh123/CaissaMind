# Wave 3 Design Note — Gemini Flash Coaching, Qdrant RAG & Opening Tree

- **Branch:** `wave3/ai-coaching-rag` (from `origin/main` `b44cf4a`)
- **Goal:** Ship live multi-agent AI coaching behind safe feature flags, **Qdrant** vector RAG (with deterministic local fallback for CI/offline dev), **PostgreSQL opening-tree + blunders** schema (replacing Neo4j), **Redis response caching**, and frontend coaching hooks — plus **`ci-wave3.yml`** testing live **Qdrant + Redis** service containers.

## Architecture

1. **Opening Tree & Blunders Schema (`backend/models/opening_tree.py`, `backend/services/opening_tree_service.py`)**
   - `opening_nodes`: canonical FEN (`position_fen` unique indexed), `eco`, `name`, `path` (materialized path string — maps directly to Postgres `ltree` in Wave 5 migrations), `depth`.
   - `opening_edges`: `parent_id`, `child_id`, `san`, `games_count`, `avg_eval_cp` (supports **transpositions** DAG without Neo4j).
   - `opening_blunders`: `node_id`, `user_id`, `game_id`, `blunder_move`, `best_move`, `eval_drop_cp`, `created_at` (indexed on `(user_id, node_id)`).
   - `lookup_opening_tree(db, fen, user_id, max_depth=3)` uses BFS/SQL traversal (and recursive CTE on Postgres) returning matching node, candidate continuations, and that user's recorded blunders.

2. **Qdrant RAG (`backend/rag/corpus.py`, `backend/rag/vector_store.py`)**
   - Curated chess concept corpus (endgames, tactical motifs, opening structures, archetype playbooks).
   - Deterministic, dependency-free hashed n-gram embedding (`256`-dim unit vector) so local CI and live **Qdrant** work identically with zero heavy ML downloads; swappable for Gemini/OpenAI embeddings later via `embed_text()`.
   - Selected via `VECTOR_STORE=local|qdrant` (default `local`; `qdrant` talks directly to Qdrant REST API via `httpx` — zero extra heavyweight SDK required, works identically on Python 3.12 & 3.14!).

3. **LLM Provider Client (`backend/services/llm_client.py`)**
   - Selected via `LLM_PROVIDER=disabled|gemini|ollama` (default `disabled` → HTTP `503`).
   - Uses `httpx` directly against **Gemini Flash** (`gemini-2.0-flash`) REST API (`generateContent`) and optional SSE streaming helper, or local **Ollama** (`/api/generate`). Never logs API keys; enforces timeouts and token caps.

4. **Multi-Agent Coaching Pipeline (`backend/services/coaching_service.py`)**
   - **Agent 1 (`GameParserAgent`):** validates PGN/FEN via `python-chess`, extracts move count, legal SAN candidates, phase, and critical material/turn context.
   - **Agent 2 (`CognitiveAnalyserAgent`):** pulls the player's `BlindSpotRecord`s, `FaceScoreRecord` averages (Wave 1), and `opening_blunders` at the current FEN.
   - **Agent 3 (`ArchetypeCoachAgent`):** maps player archetype (`Attacker`, `Positional`, `Tactical`, `Universal`, `Endgame Specialist`) to champion coach persona & RAG-grounded coaching prompt.
   - **Agent 4 (`FaceGazeSynthesiserAgent`):** appends stress/focus coaching insight when `FaceScoreRecord` data exists (gracefully skipped otherwise).
   - **Redis Response Cache:** caches identical `(canonical_fen, archetype, prompt_hash)` responses for `1800s`.
   - **Defense-in-Depth:** `LLMInputGuardMiddleware` mounted in `backend/main.py` + direct `LLMInputGuard().scan()` + `LLMOutputValidator().validate()` + legal-SAN check for `suggestedMoveSAN`.

5. **API Routes (`backend/routers/coaching.py`)**
   - `GET /coaching/blindspots/{user_id}` *(existing, owner-only)*
   - `GET /coaching/archetype/{user_id}` *(owner-only, matches `coaching.api.ts`)*
   - `GET /coaching/opening-tree?fen=...` *(owner-only blunders + public tree nodes)*
   - `POST /coaching/ask` & `POST /coaching/chat` *(rate limited `30/min`, `400` injection, `503` disabled, `403` cross-user)*
   - `GET /coaching/review/{game_id}` & `POST /coaching/game-review/{game_id}` *(owner-only game review)*

6. **CI (`ci-wave3.yml`)**
   - Spins up **`qdrant/qdrant:latest`** + **`redis:7-alpine`** service containers.
   - Verifies unit/mocked-LLM tests (injection `400`, leak/off-topic fallback, illegal SAN stripped, cross-user `403`, disabled `503`), Postgres/SQLite opening-tree traversal, AND **live Qdrant REST upsert/search/delete + Redis caching**.
