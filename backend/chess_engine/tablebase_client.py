"""
TECHNICAL: Client for Syzygy endgame tablebase via Lichess API.
           Only activates for positions with 7 or fewer pieces.
           Caches results in Redis (TTL 1 hour) to minimise API calls.
           Respects Lichess rate limit of 8 requests/second with
           a 150ms inter-request delay.
PLAIN ENGLISH: For chess positions near the end of the game where
               there are only 7 or fewer pieces left, looks up
               the perfect result and best move from the tablebase.
               Remembers previous results so it does not ask
               Lichess for the same position twice.
Phase: 4 | Sprint: 4-1
"""
import os
import time
import json
import logging
import inspect
import httpx
import chess
from backend.chess_engine.san_validator import SANValidator, SANValidationError

logger = logging.getLogger(__name__)

TABLEBASE_URL = os.getenv("TABLEBASE_URL", "https://tablebase.lichess.ovh/standard")
REDIS_TTL_SECONDS = 3600  # 1 hour


class TablebaseClient:
    """
    TECHNICAL: Wraps Lichess Syzygy tablebase API with Redis caching
               and piece-count gating. All move outputs validated SAN.
    PLAIN ENGLISH: Looks up perfect endgame play and caches results.
    """

    def __init__(self):
        """
        TECHNICAL: Initialises SANValidator and optional Redis client.
                   Redis is optional — tablebase works without it,
                   just without caching.
        PLAIN ENGLISH: Sets up the tablebase client.
        Phase: 4 | Sprint: 4-1
        """
        self.san = SANValidator()
        self._redis = None
        self._last_request_time = 0.0
        self._try_init_redis()

    def _try_init_redis(self) -> None:
        """
        TECHNICAL: Attempts to import and connect Redis client.
                   Silently continues if Redis unavailable.
        PLAIN ENGLISH: Tries to set up the cache. Continues without
                       it if Redis is not running.
        Phase: 4 | Sprint: 4-1
        """
        try:
            from backend.database.redis_client import get_redis_client
            self._redis = get_redis_client()
        except Exception:
            logger.warning("Redis unavailable — tablebase caching disabled")

    def piece_count(self, fen: str) -> int:
        """
        TECHNICAL: Counts total pieces on board from FEN string
                   by parsing the board segment (before first space)
                   and counting non-empty, non-slash characters.
        PLAIN ENGLISH: Counts how many pieces are currently on
                       the chess board.
        Phase: 4 | Sprint: 4-1
        """
        board_part = fen.split(" ")[0]
        return sum(
            1 for c in board_part
            if c.isalpha()
        )

    def should_activate(self, fen: str) -> bool:
        """
        TECHNICAL: Returns True if piece_count(fen) <= 7.
                   Tablebase only covers positions up to 7 pieces.
        PLAIN ENGLISH: Returns True if this position has few enough
                       pieces for tablebase lookup to work.
        Phase: 4 | Sprint: 4-1
        """
        return self.piece_count(fen) <= 7

    def _rate_limit(self) -> None:
        """
        TECHNICAL: Enforces 150ms minimum gap between API requests
                   to stay within Lichess rate limit of 8 req/sec.
        PLAIN ENGLISH: Waits a short time between requests so we
                       do not overload the Lichess server.
        Phase: 4 | Sprint: 4-1
        """
        elapsed = time.time() - self._last_request_time
        if elapsed < 0.15:
            time.sleep(0.15 - elapsed)
        self._last_request_time = time.time()

    def _maybe_await(self, value):
        """
        TECHNICAL: Resolves coroutine Redis results if the client
                   is async; otherwise returns the value as-is.
        PLAIN ENGLISH: Works with both simple and async caches.
        Phase: 4 | Sprint: 4-1
        """
        if inspect.isawaitable(value):
            import asyncio
            return asyncio.run(value)
        return value

    def _cache_get(self, fen: str) -> dict | None:
        """
        TECHNICAL: Attempts Redis cache lookup using FEN as key.
                   Returns parsed dict or None on miss/error.
        PLAIN ENGLISH: Checks if we already looked up this position.
        Phase: 4 | Sprint: 4-1
        """
        if not self._redis:
            return None
        try:
            cached = self._maybe_await(self._redis.get(f"tablebase:{fen}"))
            if cached:
                return json.loads(cached)
        except Exception:
            pass
        return None

    def _cache_set(self, fen: str, data: dict) -> None:
        """
        TECHNICAL: Stores result in Redis with TTL. Silent on failure.
        PLAIN ENGLISH: Saves the result so we do not look it up again.
        Phase: 4 | Sprint: 4-1
        """
        if not self._redis:
            return
        try:
            setter = getattr(self._redis, "setex", None)
            if setter is None:
                return
            self._maybe_await(
                setter(
                    f"tablebase:{fen}",
                    REDIS_TTL_SECONDS,
                    json.dumps(data)
                )
            )
        except Exception:
            pass

    def query(self, fen: str) -> dict | None:
        """
        TECHNICAL: Queries Lichess Syzygy tablebase API for FEN.
                   Returns None immediately if > 7 pieces.
                   Checks Redis cache before API call.
                   Validates best_move as SAN before returning.
        PLAIN ENGLISH: Looks up perfect play for an endgame position.
                       Returns None if too many pieces on the board.
                       Uses cached result if available.
        Phase: 4 | Sprint: 4-1
        """
        if not self.should_activate(fen):
            return None

        cached = self._cache_get(fen)
        if cached:
            logger.debug(f"Tablebase cache hit: {fen}")
            return cached

        self._rate_limit()

        try:
            response = httpx.get(
                TABLEBASE_URL,
                params={"fen": fen},
                timeout=10.0
            )
            response.raise_for_status()
            data = response.json()

            best_uci = data.get("moves", [{}])[0].get("uci", "")
            best_san = ""
            if best_uci:
                try:
                    board = chess.Board(fen)
                    uci_move = chess.Move.from_uci(best_uci)
                    best_san = self.san.to_san(board, uci_move)
                except (Exception, SANValidationError):
                    best_san = ""

            result = {
                "result": data.get("category", "unknown"),
                "dtm": data.get("dtm"),
                "dtz": data.get("dtz"),
                "best_move": best_san,
                "best_move_uci": best_uci,
                "category": data.get("category", "unknown"),
                "piece_count": self.piece_count(fen)
            }

            self._cache_set(fen, result)
            return result

        except httpx.HTTPStatusError as e:
            logger.warning(f"Tablebase API error {e.response.status_code}")
            return None
        except Exception as e:
            logger.warning(f"Tablebase query error: {e}")
            return None
