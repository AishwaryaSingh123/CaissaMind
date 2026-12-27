"""
TECHNICAL: Central routing layer for all chess engine requests.
           Single entry point for routers and services —
           no code outside chess_engine/ imports individual
           engine clients directly. Handles graceful degradation
           when any engine is offline. Applies SANValidator to
           all outputs. Integrates with multi_engine_consensus
           for champion coach move recommendations.
PLAIN ENGLISH: The traffic controller for all chess engines.
               Every request for engine analysis, move suggestions,
               or tablebase lookups comes here. Decides which engine
               to use, handles failures, and always returns safe
               chess moves in the correct notation.
Phase: 4 | Sprint: 4-1
"""
import logging
from backend.chess_engine.san_validator import SANValidator, SANValidationError
from backend.chess_engine.stockfish_client import StockfishClient
from backend.chess_engine.maia_client import MaiaClient
from backend.chess_engine.lczero_client import LCZeroClient
from backend.chess_engine.tablebase_client import TablebaseClient
from backend.chess_engine.opening_db_client import OpeningDBClient
from backend.chess_engine.multi_engine_consensus import compute_consensus

logger = logging.getLogger(__name__)


class EngineRouter:
    """
    TECHNICAL: Facade over all chess engine clients. All public
               methods return SAN-validated moves or structured
               dicts. Never raises exceptions to callers —
               returns error dicts instead.
    PLAIN ENGLISH: The single place where all chess engine requests
                   are handled. Always returns safe, valid moves.
    """

    def __init__(self):
        """
        TECHNICAL: Instantiates all engine clients and SANValidator.
                   Clients are lightweight to instantiate — they do
                   not start subprocesses until first use.
        PLAIN ENGLISH: Sets up all the chess engines ready for use.
        Phase: 4 | Sprint: 4-1
        """
        self.stockfish = StockfishClient()
        self.maia = MaiaClient()
        self.lczero = LCZeroClient()
        self.tablebase = TablebaseClient()
        self.opening_db = OpeningDBClient()
        self.san = SANValidator()

    def _safe_san(self, move: str | dict, fen: str) -> str | dict:
        """
        TECHNICAL: Validates string moves as SAN. Passes error dicts
                   through unchanged. Returns error dict on invalid SAN.
        PLAIN ENGLISH: Double-checks that a returned chess move is
                       written correctly before sending it out.
        Phase: 4 | Sprint: 4-1
        """
        if not isinstance(move, str):
            return move
        try:
            self.san.validate(move, fen)
            return move
        except SANValidationError as e:
            logger.error(f"SAN violation from engine: {e}")
            return {"error": str(e), "available": True}

    def analyse_position(
        self,
        fen: str,
        depth: int = 20
    ) -> dict:
        """
        TECHNICAL: Full position analysis combining Stockfish lines,
                   tablebase result if ≤7 pieces, and opening info
                   if in opening phase. Returns combined dict.
        PLAIN ENGLISH: Complete analysis of a chess position using
                       all available tools. Returns engine lines,
                       endgame result if applicable, and opening
                       name if in the opening phase.
        Phase: 4 | Sprint: 4-1
        """
        result = {
            "engine_lines": [],
            "tablebase": None,
            "opening": None,
            "evaluation": None
        }

        try:
            # Always run Stockfish analysis
            sf_result = self.stockfish.analyse(fen, depth=depth)
            if isinstance(sf_result, list):
                result["engine_lines"] = sf_result
            if isinstance(sf_result, dict) and "error" not in sf_result:
                result["engine_lines"] = [sf_result]

            # Evaluation
            eval_result = self.stockfish.evaluate(fen)
            if "error" not in eval_result:
                result["evaluation"] = eval_result

            # Tablebase if applicable
            if self.tablebase.should_activate(fen):
                result["tablebase"] = self.tablebase.query(fen)

            # Opening database lookup
            opening = self.opening_db.query(fen)
            if opening:
                result["opening"] = opening
        except Exception as e:
            logger.error(f"analyse_position error: {e}")
            result["error"] = str(e)

        return result

    def get_human_move(
        self,
        fen: str,
        elo: int = 1500
    ) -> str | dict:
        """
        TECHNICAL: Returns Maia human move prediction. Falls back
                   to Stockfish at reduced depth if Maia unavailable.
        PLAIN ENGLISH: Returns what a human player of the given
                       skill level would likely play here.
        Phase: 4 | Sprint: 4-1
        """
        try:
            result = self.maia.predict_move(fen, elo=elo)

            if isinstance(result, dict) and "error" in result:
                logger.warning("Maia unavailable — using Stockfish fallback")
                result = self.stockfish.get_best_move(fen, depth=8)

            return self._safe_san(result, fen)
        except Exception as e:
            logger.error(f"get_human_move error: {e}")
            return {"error": str(e), "available": False}

    def get_sparring_move(
        self,
        fen: str,
        elo_target: int = 1500
    ) -> str | dict:
        """
        TECHNICAL: Returns LCZero move at ELO-calibrated node count.
                   Falls back to LCZero._stockfish_fallback if offline.
        PLAIN ENGLISH: Returns the sparring bot's move calibrated
                       to the target skill level.
        Phase: 4 | Sprint: 4-1
        """
        try:
            self.lczero.set_skill_level(elo_target)
            return self._safe_san(self.lczero.get_move(fen), fen)
        except Exception as e:
            logger.error(f"get_sparring_move error: {e}")
            return {"error": str(e), "available": False}

    def get_consensus_move(
        self,
        fen: str,
        champion_archetype: str,
        rag_suggestions: list[str]
    ) -> str | dict:
        """
        TECHNICAL: Multi-source consensus for champion coach move.
                   Gets top 3 Stockfish candidates and scores.
                   Gets Maia probabilities for each candidate.
                   Combines with RAG votes via compute_consensus.
                   Returns single SAN move string.
        PLAIN ENGLISH: When the coach needs to recommend one move,
                       asks the engine, the human model, and the
                       champion's historical games to vote, then
                       returns the winner. This is how the Tal coach
                       picks differently from the Kramnik coach.
        Phase: 4 | Sprint: 4-1
        """
        try:
            # Get Stockfish top candidates
            sf_lines = self.stockfish.analyse(fen, depth=18, multipv=3)
            if isinstance(sf_lines, dict) and "error" in sf_lines:
                # Stockfish offline — return first RAG suggestion or error
                if rag_suggestions:
                    return self._safe_san(rag_suggestions[0], fen)
                return {"error": "All engines offline", "available": False}

            candidates = []
            sf_scores = []
            for line in sf_lines:
                if line.get("moves"):
                    candidates.append(line["moves"][0])
                    sf_scores.append(line.get("score_cp") or 0)

            if not candidates:
                return {"error": "No engine candidates", "available": True}

            # Get Maia probabilities for each candidate
            maia_probs = []
            for move in candidates:
                prob = self.maia.get_human_probability(fen, move)
                maia_probs.append(prob)

            # Compute consensus
            winner = compute_consensus(
                candidates=candidates,
                stockfish_scores=sf_scores,
                maia_probabilities=maia_probs,
                rag_votes=rag_suggestions,
                archetype=champion_archetype
            )

            return self._safe_san(winner, fen)

        except Exception as e:
            logger.error(f"Consensus move error: {e}")
            if rag_suggestions:
                return self._safe_san(rag_suggestions[0], fen)
            return {"error": str(e), "available": False}

    def get_engine_status(self) -> dict:
        """
        TECHNICAL: Returns availability dict for all engine clients.
                   Used by admin panel /health endpoint.
        PLAIN ENGLISH: Returns which chess engines are currently
                       online and working. Shown in the admin panel.
        Phase: 4 | Sprint: 4-1
        """
        try:
            return {
                "stockfish": self.stockfish.is_available(),
                "maia": self.maia.is_available(),
                "lczero": self.lczero.is_available(),
                "tablebase": True,    # API-based, always returns gracefully
                "opening_db": True,   # API-based, always returns gracefully
            }
        except Exception as e:
            logger.error(f"get_engine_status error: {e}")
            return {
                "stockfish": False,
                "maia": False,
                "lczero": False,
                "tablebase": True,
                "opening_db": True,
            }
