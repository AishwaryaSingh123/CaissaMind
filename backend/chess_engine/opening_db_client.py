"""
TECHNICAL: Client for Lichess Masters opening explorer API.
           Returns opening name, ECO code, move statistics, and
           top master moves for any position in the opening database.
           Caches results in Redis (TTL 24 hours — openings are stable).
           All move outputs validated as SAN before returning.
PLAIN ENGLISH: Looks up what famous chess players have played
               in any given position and returns the opening name,
               statistics, and most popular moves. Results are
               cached for 24 hours since opening theory never changes.
Phase: 4 | Sprint: 4-1
"""
import os
import json
import logging
import inspect
import httpx
import chess
from backend.chess_engine.san_validator import SANValidator, SANValidationError

logger = logging.getLogger(__name__)

OPENING_EXPLORER_URL = os.getenv(
    "OPENING_EXPLORER_URL",
    "https://explorer.lichess.ovh/masters"
)
REDIS_TTL_SECONDS = 86400  # 24 hours


class OpeningDBClient:
    """
    TECHNICAL: Wraps Lichess Masters opening explorer with Redis
               caching and SAN validation on all move outputs.
    PLAIN ENGLISH: Looks up chess openings and caches results.
    """

    def __init__(self):
        """
        TECHNICAL: Initialises SANValidator and optional Redis.
        PLAIN ENGLISH: Sets up the opening database client.
        Phase: 4 | Sprint: 4-1
        """
        self.san = SANValidator()
        self._redis = None
        self._try_init_redis()

    def _try_init_redis(self) -> None:
        """
        TECHNICAL: Attempts Redis connection. Silent on failure.
        PLAIN ENGLISH: Tries to connect to the cache.
        Phase: 4 | Sprint: 4-1
        """
        try:
            from backend.database.redis_client import get_redis_client
            self._redis = get_redis_client()
        except Exception:
            logger.warning("Redis unavailable — opening cache disabled")

    def _cache_key(self, fen: str) -> str:
        """
        TECHNICAL: Creates Redis key from FEN, replacing spaces
                   with underscores for key safety.
        PLAIN ENGLISH: Creates a storage key for the position.
        Phase: 4 | Sprint: 4-1
        """
        return f"opening:{fen.replace(' ', '_')}"

    def _maybe_await(self, value):
        """
        TECHNICAL: Resolves coroutine Redis results if needed.
        PLAIN ENGLISH: Works with both simple and async caches.
        Phase: 4 | Sprint: 4-1
        """
        if inspect.isawaitable(value):
            import asyncio
            return asyncio.run(value)
        return value

    def _cache_get(self, fen: str) -> dict | None:
        """
        TECHNICAL: Attempts Redis lookup. Returns None on miss/error.
        PLAIN ENGLISH: Checks if we already looked up this opening.
        Phase: 4 | Sprint: 4-1
        """
        if not self._redis:
            return None
        try:
            cached = self._maybe_await(self._redis.get(self._cache_key(fen)))
            if cached:
                return json.loads(cached)
        except Exception:
            pass
        return None

    def _cache_set(self, fen: str, data: dict) -> None:
        """
        TECHNICAL: Stores result in Redis with 24h TTL.
        PLAIN ENGLISH: Saves the opening lookup result.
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
                    self._cache_key(fen),
                    REDIS_TTL_SECONDS,
                    json.dumps(data)
                )
            )
        except Exception:
            pass

    def query(self, fen: str) -> dict | None:
        """
        TECHNICAL: Queries Lichess Masters opening explorer for FEN.
                   Converts all UCI moves in response to SAN.
                   Returns None if position not in masters database.
                   Caches successful results for 24 hours.
        PLAIN ENGLISH: Looks up what moves master players have made
                       in this exact position. Returns the opening
                       name, how many games, and the most popular moves.
        Phase: 4 | Sprint: 4-1
        """
        cached = self._cache_get(fen)
        if cached:
            logger.debug(f"Opening cache hit: {fen[:30]}...")
            return cached

        try:
            response = httpx.get(
                OPENING_EXPLORER_URL,
                params={"fen": fen, "moves": 10, "topGames": 0},
                timeout=10.0
            )
            response.raise_for_status()
            data = response.json()

            total = (
                data.get("white", 0) +
                data.get("draws", 0) +
                data.get("black", 0)
            )

            if total == 0:
                return None

            board = chess.Board(fen)
            top_moves = []

            for move_data in data.get("moves", [])[:5]:
                uci = move_data.get("uci", "")
                if not uci:
                    continue
                try:
                    uci_move = chess.Move.from_uci(uci)
                    san = self.san.to_san(board, uci_move)
                    top_moves.append({
                        "move": san,
                        "games": (
                            move_data.get("white", 0) +
                            move_data.get("draws", 0) +
                            move_data.get("black", 0)
                        ),
                        "white_wins": move_data.get("white", 0),
                        "draws": move_data.get("draws", 0),
                        "black_wins": move_data.get("black", 0)
                    })
                except (Exception, SANValidationError):
                    continue

            opening = data.get("opening") or {}
            result = {
                "opening_name": opening.get("name", "Unknown Opening"),
                "eco_code": opening.get("eco", ""),
                "total_games": total,
                "white_wins": data.get("white", 0),
                "draws": data.get("draws", 0),
                "black_wins": data.get("black", 0),
                "top_moves": top_moves
            }

            self._cache_set(fen, result)
            return result

        except httpx.HTTPStatusError as e:
            logger.warning(
                f"Opening DB API error {e.response.status_code}: {fen[:30]}"
            )
            return None
        except Exception as e:
            logger.warning(f"Opening DB query error: {e}")
            return None

    def get_opening_name(self, fen: str) -> str | None:
        """
        TECHNICAL: Convenience method returning just opening name
                   and ECO code string. Returns None if not found.
        PLAIN ENGLISH: Returns just the name of the opening being
                       played, like 'Ruy Lopez, Berlin Defence'.
        Phase: 4 | Sprint: 4-1
        """
        result = self.query(fen)
        if not result:
            return None
        eco = result.get("eco_code", "")
        name = result.get("opening_name", "")
        if eco and name:
            return f"{name} ({eco})"
        return name or None
