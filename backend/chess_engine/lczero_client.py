"""
TECHNICAL: Client for Leela Chess Zero (LCZero/lc0) neural network
           engine used as the personalised sparring bot. Runs lc0
           binary via subprocess using python-chess engine protocol.
           Reads LC0_PATH and LC0_WEIGHTS_PATH from environment.
           Falls back to Stockfish with randomisation if lc0 is
           not installed.
PLAIN ENGLISH: Controls the LCZero chess engine which plays more
               like a human than Stockfish. Used for the sparring
               bot feature. If LCZero is not installed, falls back
               to a Stockfish-based simulation.
Phase: 4 | Sprint: 4-1
"""
import os
import logging
import chess
import chess.engine
from backend.chess_engine.san_validator import SANValidator

logger = logging.getLogger(__name__)

LC0_PATH = os.getenv("LC0_PATH", "lc0")
LC0_WEIGHTS_PATH = os.getenv("LC0_WEIGHTS_PATH", "")

# ELO → node count mapping for skill simulation
ELO_NODE_MAP = [
    (800,  50),
    (1000, 100),
    (1200, 200),
    (1400, 400),
    (1600, 800),
    (1800, 1600),
    (2000, 3200),
    (2200, 6400),
]


class LCZeroClient:
    """
    TECHNICAL: Wraps lc0 binary via python-chess engine protocol.
               Skill level controlled by node count — fewer nodes
               produces weaker, more human-like play.
    PLAIN ENGLISH: Controls LCZero and adjusts its strength by
                   limiting how many positions it looks at.
    """

    def __init__(self):
        """
        TECHNICAL: Initialises SANValidator and reads engine paths
                   from environment. Does not start engine process.
        PLAIN ENGLISH: Sets up the LCZero client without starting
                       the engine yet.
        Phase: 4 | Sprint: 4-1
        """
        self.san = SANValidator()
        self._path = LC0_PATH
        self._weights = LC0_WEIGHTS_PATH
        self._current_nodes = 800

    def _open_engine(self) -> chess.engine.SimpleEngine:
        """
        TECHNICAL: Opens lc0 via UCI then applies WeightsFile if set.
                   python-chess popen_uci does not accept engine options.
        PLAIN ENGLISH: Starts LCZero and loads its neural network
                       file when a path is configured.
        Phase: 4 | Sprint: 4-1
        """
        engine = chess.engine.SimpleEngine.popen_uci(self._path)
        if self._weights:
            engine.configure({"WeightsFile": self._weights})
        return engine

    def is_available(self) -> bool:
        """
        TECHNICAL: Attempts to open lc0 subprocess. Returns False
                   if binary not found or weights not loadable.
        PLAIN ENGLISH: Checks if LCZero is installed and working.
        Phase: 4 | Sprint: 4-1
        """
        try:
            engine = self._open_engine()
            engine.close()
            return True
        except Exception:
            return False

    def set_skill_level(self, elo_target: int) -> None:
        """
        TECHNICAL: Maps elo_target to node count using ELO_NODE_MAP.
                   Uses bisect-style lookup — finds highest bracket
                   not exceeding elo_target.
        PLAIN ENGLISH: Sets LCZero to play at roughly the skill level
                       of a player with the given ELO rating.
        Phase: 4 | Sprint: 4-1
        """
        nodes = ELO_NODE_MAP[0][1]
        for elo_threshold, node_count in ELO_NODE_MAP:
            if elo_target >= elo_threshold:
                nodes = node_count
        self._current_nodes = nodes
        logger.info(
            f"LCZero skill set: ELO {elo_target} → {nodes} nodes"
        )

    def get_move(
        self,
        fen: str,
        nodes: int | None = None
    ) -> str | dict:
        """
        TECHNICAL: Returns LCZero move for the position using
                   current node count (or override). Output is
                   converted from UCI to SAN via python-chess.
                   Falls back to Stockfish simulation if unavailable.
        PLAIN ENGLISH: Asks LCZero for its move in the position.
                       Uses the skill level set by set_skill_level().
                       Falls back to a Stockfish approximation if
                       LCZero is not installed.
        Phase: 4 | Sprint: 4-1
        """
        node_count = nodes or self._current_nodes

        if not self.is_available():
            logger.warning(
                "LCZero unavailable — using Stockfish fallback"
            )
            return self._stockfish_fallback(fen, node_count)

        try:
            board = chess.Board(fen)
            engine = self._open_engine()
            result = engine.play(
                board,
                chess.engine.Limit(nodes=node_count)
            )
            engine.close()
            return self.san.to_san(board, result.move)

        except Exception as e:
            logger.error(f"LCZero get_move error: {e}")
            return self._stockfish_fallback(fen, node_count)

    def get_move_with_policy(
        self,
        fen: str,
        nodes: int | None = None
    ) -> dict:
        """
        TECHNICAL: Returns move with a simplified policy dict showing
                   top candidate moves and relative scores from
                   Stockfish multipv analysis (LCZero policy output
                   requires custom builds — using engine lines as proxy).
        PLAIN ENGLISH: Returns the chosen move plus a breakdown of
                       other moves considered and how likely each was.
        Phase: 4 | Sprint: 4-1
        """
        move = self.get_move(fen, nodes)
        if isinstance(move, dict):
            return move

        # Build simple policy from Stockfish multipv as proxy
        policy: dict[str, float] = {move: 1.0}
        try:
            from backend.chess_engine.stockfish_client import (
                StockfishClient
            )
            sf = StockfishClient()
            if sf.is_available():
                lines = sf.analyse(fen, depth=10, multipv=5)
                if isinstance(lines, list) and lines:
                    total_score = sum(
                        abs(l.get("score_cp") or 0) + 1
                        for l in lines
                    )
                    for line in lines:
                        if line.get("moves"):
                            m = line["moves"][0]
                            raw = abs(line.get("score_cp") or 0) + 1
                            policy[m] = round(raw / total_score, 3)
        except Exception:
            pass

        return {
            "best_move": move,
            "policy": policy,
            "nodes_used": nodes or self._current_nodes
        }

    def _stockfish_fallback(
        self,
        fen: str,
        nodes: int
    ) -> str | dict:
        """
        TECHNICAL: Uses Stockfish at depth proportional to nodes
                   with slight randomisation to approximate human
                   play when LCZero is unavailable.
        PLAIN ENGLISH: Uses Stockfish as a backup when LCZero is
                       not installed, adjusted to play at a similar
                       strength.
        Phase: 4 | Sprint: 4-1
        """
        import random
        try:
            from backend.chess_engine.stockfish_client import (
                StockfishClient
            )
            sf = StockfishClient()
            if not sf.is_available():
                return {"error": "Both LCZero and Stockfish offline",
                        "available": False}

            # Map nodes to approximate depth
            depth = max(3, min(15, nodes // 200 + 3))
            lines = sf.analyse(fen, depth=depth, multipv=3)

            if isinstance(lines, dict):
                return lines

            if not lines:
                return {"error": "No moves found", "available": True}

            # Add randomisation — prefer top moves but occasionally
            # pick second or third best to simulate human error
            weights = [0.70, 0.20, 0.10][:len(lines)]
            chosen = random.choices(lines, weights=weights, k=1)[0]

            if chosen.get("moves"):
                return chosen["moves"][0]

            return {"error": "No move in analysis line",
                    "available": True}

        except Exception as e:
            logger.error(f"Stockfish fallback error: {e}")
            return {"error": str(e), "available": False}
