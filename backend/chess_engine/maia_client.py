"""
TECHNICAL: Client for Maia chess — a neural network that predicts
           human moves at specified ELO levels. Uses Lichess cloud
           analysis API as the primary source (no local model
           required for MVP). Falls back gracefully if unavailable.
PLAIN ENGLISH: Gets predictions for what a human chess player
               of a given skill level would play in a position.
               Unlike Stockfish which finds the best move, Maia
               finds the most human move.
Phase: 4 | Sprint: 4-1
"""
import os
import logging
import httpx
import chess
from backend.chess_engine.san_validator import SANValidator

logger = logging.getLogger(__name__)

LICHESS_TOKEN = os.getenv("LICHESS_TOKEN", "")
LICHESS_API_BASE = os.getenv("LICHESS_API_BASE", "https://lichess.org/api")
LICHESS_STATUS_URL = os.getenv(
    "LICHESS_STATUS_URL",
    "https://lichess.org/api/status"
)


class MaiaClient:
    """
    TECHNICAL: Wraps Lichess cloud analysis endpoint to get
               human-move probabilities. All outputs validated as SAN.
    PLAIN ENGLISH: Uses Lichess to find what moves human players
                   actually play in any given position.
    """

    def __init__(self):
        """
        TECHNICAL: Initialises HTTP client and SANValidator.
        PLAIN ENGLISH: Sets up the Maia client.
        Phase: 4 | Sprint: 4-1
        """
        self.san = SANValidator()
        self.base_url = LICHESS_API_BASE
        self.headers = {}
        if LICHESS_TOKEN:
            self.headers["Authorization"] = f"Bearer {LICHESS_TOKEN}"

    def predict_move(
        self,
        fen: str,
        elo: int = 1500
    ) -> str | dict:
        """
        TECHNICAL: Queries Lichess opening/cloud analysis for
                   position moves sorted by human frequency.
                   Returns most common move for given ELO band.
                   Output validated as SAN.
        PLAIN ENGLISH: Returns the move that human players of
                       the given skill level play most often
                       in this position.
        Phase: 4 | Sprint: 4-1
        """
        if not self.is_available():
            return {"error": "Maia/Lichess unavailable", "available": False}

        try:
            params = {
                "fen": fen,
                "speeds": "rapid,classical",
                "ratings": self._elo_to_rating_bracket(elo),
                "moves": 5
            }
            response = httpx.get(
                f"{self.base_url}/opening-explorer/lichess",
                params=params,
                headers=self.headers,
                timeout=10.0
            )
            response.raise_for_status()
            data = response.json()
            moves = data.get("moves", [])
            if not moves:
                return {"error": "No human moves found", "available": True}
            top_move = moves[0]["uci"]
            board = chess.Board(fen)
            uci = chess.Move.from_uci(top_move)
            return self.san.to_san(board, uci)
        except Exception as e:
            logger.warning(f"Maia predict_move error: {e}")
            return {"error": str(e), "available": False}

    def get_human_probability(
        self,
        fen: str,
        move: str
    ) -> float:
        """
        TECHNICAL: Returns probability (0.0–1.0) that a human
                   would play the given SAN move in the position.
                   Calculated from Lichess move frequency data.
        PLAIN ENGLISH: Returns how likely a human player is to
                       play a specific move (0 = almost never,
                       1 = almost always).
        Phase: 4 | Sprint: 4-1
        """
        try:
            response = httpx.get(
                f"{self.base_url}/opening-explorer/lichess",
                params={"fen": fen, "moves": 20},
                headers=self.headers,
                timeout=10.0
            )
            response.raise_for_status()
            data = response.json()
            moves = data.get("moves", [])
            total = sum(m["white"] + m["draws"] + m["black"] for m in moves)
            if total == 0:
                return 0.0
            board = chess.Board(fen)
            try:
                uci_move = board.parse_san(move).uci()
            except Exception:
                return 0.0
            for m in moves:
                if m["uci"] == uci_move:
                    move_total = m["white"] + m["draws"] + m["black"]
                    return round(move_total / total, 3)
            return 0.0
        except Exception as e:
            logger.warning(f"Human probability error: {e}")
            return 0.0

    def is_available(self) -> bool:
        """
        TECHNICAL: Checks Lichess API reachability with a lightweight
                   GET request to the status endpoint.
        PLAIN ENGLISH: Checks if the Lichess service is reachable.
        Phase: 4 | Sprint: 4-1
        """
        try:
            r = httpx.get(
                LICHESS_STATUS_URL,
                timeout=5.0
            )
            return r.status_code == 200
        except Exception:
            return False

    def _elo_to_rating_bracket(self, elo: int) -> str:
        """
        TECHNICAL: Maps ELO integer to Lichess rating bracket string
                   for the opening explorer API parameter.
        PLAIN ENGLISH: Converts a player's rating to the format
                       Lichess uses to filter games by skill level.
        Phase: 4 | Sprint: 4-1
        """
        if elo < 1000:
            return "600,1000"
        elif elo < 1400:
            return "1000,1200,1400"
        elif elo < 1800:
            return "1400,1600,1800"
        elif elo < 2200:
            return "1800,2000,2200"
        else:
            return "2200,2500"
