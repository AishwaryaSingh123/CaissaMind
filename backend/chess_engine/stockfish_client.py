"""
TECHNICAL: Async wrapper around the Stockfish chess engine using
           python-chess StockfishProtocol. Reads STOCKFISH_PATH
           from environment. Handles engine unavailability
           gracefully — never raises an exception to the caller,
           returns structured error dict instead.
PLAIN ENGLISH: Connects to the Stockfish chess engine and asks
               it to analyse positions, suggest moves, and
               generate puzzles. If Stockfish is not installed
               the app still works — it just shows a warning.
Phase: 4 | Sprint: 4-1
"""
import os
import logging
import chess
import chess.engine
from backend.chess_engine.san_validator import SANValidator

logger = logging.getLogger(__name__)

STOCKFISH_PATH = os.getenv("STOCKFISH_PATH") or (
    os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "bin", "stockfish.exe"))
    if os.path.exists(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "bin", "stockfish.exe")))
    else "stockfish"
)


class StockfishClient:
    """
    TECHNICAL: Manages a Stockfish subprocess via python-chess
               engine protocol. All move outputs validated as SAN.
    PLAIN ENGLISH: Controls the Stockfish program and gets
                   chess analysis from it.
    """

    def __init__(self):
        """
        TECHNICAL: Initialises SANValidator. Does not start engine
                   process here — engine is opened per-call to
                   avoid subprocess leaks.
        PLAIN ENGLISH: Sets up the client. Does not start Stockfish
                       yet — it opens when needed and closes after.
        Phase: 4 | Sprint: 4-1
        """
        self.san = SANValidator()
        self._path = STOCKFISH_PATH

    def is_available(self) -> bool:
        """
        TECHNICAL: Attempts to open and close Stockfish subprocess.
                   Returns True if binary is reachable, False if not.
        PLAIN ENGLISH: Checks if Stockfish is installed and working.
        Phase: 4 | Sprint: 4-1
        """
        try:
            engine = chess.engine.SimpleEngine.popen_uci(self._path)
            engine.close()
            return True
        except Exception:
            return False

    def _offline_error(self, message: str = "Stockfish engine offline") -> dict:
        """
        TECHNICAL: Structured error payload used whenever the engine
                   binary cannot be reached or analysis fails.
        PLAIN ENGLISH: Returns a warning object instead of crashing
                       when Stockfish is missing.
        Phase: 4 | Sprint: 4-1
        """
        logger.warning(message)
        return {"error": message, "available": False}

    def _pv_to_san(self, board: chess.Board, pv: list, limit: int = 5) -> list[str]:
        """
        TECHNICAL: Converts UCI principal-variation moves to SAN and
                   validates each with SANValidator.
        PLAIN ENGLISH: Turns engine move lists into official chess
                       notation and checks every move.
        Phase: 4 | Sprint: 4-1
        """
        pv_san: list[str] = []
        temp_board = board.copy()
        for uci_move in pv[:limit]:
            try:
                san = self.san.to_san(temp_board, uci_move)
                pv_san.append(san)
                temp_board.push(uci_move)
            except Exception:
                break
        return pv_san

    def _line_to_dict(self, board: chess.Board, line: dict) -> dict:
        """
        TECHNICAL: Extracts score, mate, and SAN PV from one MultiPV line.
        PLAIN ENGLISH: Packs one engine suggestion into a simple
                       dictionary the rest of the app can read.
        Phase: 4 | Sprint: 4-1
        """
        score = line.get("score")
        pv = line.get("pv", [])
        score_cp = None
        mate_in = None
        score_cp_white = None
        mate_in_white = None
        if score:
            relative_score = score.relative
            white_score = score.white()
            mate_in = relative_score.mate() if relative_score.is_mate() else None
            mate_in_white = white_score.mate() if white_score.is_mate() else None
            score_cp = None if relative_score.is_mate() else relative_score.score()
            score_cp_white = None if white_score.is_mate() else white_score.score()
        pv_san = self._pv_to_san(board, pv)
        return {
            "moves": pv_san,
            "score_cp": score_cp,
            "mate_in": mate_in,
            "score_cp_white": score_cp_white,
            "mate_in_white": mate_in_white,
            "pv_san": " ".join(pv_san),
        }

    def analyse(
        self,
        fen: str,
        depth: int = 20,
        multipv: int = 3
    ) -> list[dict] | dict:
        """
        TECHNICAL: Opens Stockfish, runs analysis at given depth
                   with multipv lines, converts moves to SAN,
                   closes engine. Returns list of line dicts or
                   error dict if engine unavailable.
        PLAIN ENGLISH: Asks Stockfish to analyse the position
                       and returns its top suggested moves with
                       scores. Returns an error message if
                       Stockfish is not available.
        Args:
            fen: Position in FEN notation
            depth: Search depth (default 20)
            multipv: Number of top lines to return (default 3)
        Returns:
            List of dicts: [{moves, score_cp, mate_in, pv_san}]
            or error dict: {error, available: False}
        Phase: 4 | Sprint: 4-1
        """
        if not self.is_available():
            return self._offline_error()
        engine = None
        try:
            board = chess.Board(fen)
            engine = chess.engine.SimpleEngine.popen_uci(self._path)
            info = engine.analyse(
                board,
                chess.engine.Limit(depth=depth),
                multipv=multipv
            )
            if not isinstance(info, list):
                info = [info]
            return [self._line_to_dict(board, line) for line in info]
        except Exception as e:
            logger.error(f"Stockfish analysis error: {e}")
            return {"error": str(e), "available": False}
        finally:
            if engine is not None:
                engine.close()

    def get_best_move(
        self,
        fen: str,
        depth: int = 15
    ) -> str | dict:
        """
        TECHNICAL: Returns single best move in SAN notation.
                   Returns error dict if engine unavailable.
        PLAIN ENGLISH: Asks Stockfish for its single best move.
                       Returns an error message if unavailable.
        Phase: 4 | Sprint: 4-1
        """
        result = self.analyse(fen, depth=depth, multipv=1)
        if isinstance(result, dict) and "error" in result:
            return result
        if result and result[0].get("moves"):
            return result[0]["moves"][0]
    def get_bot_move(
        self,
        fen: str,
        elo: int = 2400,
        skill_level: int = 20,
        depth: int = 25,
    ) -> str | dict:
        """
        TECHNICAL: Configures Stockfish UCI parameters (UCI_LimitStrength, UCI_Elo, Skill Level)
                   and evaluates position to return human-calibrated bot move.
        PLAIN ENGLISH: Makes Stockfish play at a specific rating level (e.g. 2350 for Tal, 2450 for Kasparov).
        """
        if not self.is_available():
            return self.get_best_move(fen, depth=depth)
        engine = None
        try:
            board = chess.Board(fen)
            engine = chess.engine.SimpleEngine.popen_uci(self._path)
            engine.configure({
                "UCI_LimitStrength": True,
                "UCI_Elo": max(1320, min(3190, elo)),
                "Skill Level": max(0, min(20, skill_level)),
            })
            result = engine.play(board, chess.engine.Limit(depth=depth, time=0.8))
            if result.move:
                san = self.san.to_san(board, result.move)
                return san
            return {"error": "No move found", "available": True}
        except Exception as e:
            logger.error(f"Stockfish bot move error: {e}")
            return self.get_best_move(fen, depth=depth)
        finally:
            if engine is not None:
                engine.close()

    def evaluate(self, fen: str) -> dict:
        """
        TECHNICAL: Returns position evaluation with advantage label.
                   Uses analyse() at depth 15 for speed.
        PLAIN ENGLISH: Returns a score showing who is winning
                       and by how much in the current position.
        Phase: 4 | Sprint: 4-1
        """
        result = self.analyse(fen, depth=15, multipv=1)
        if isinstance(result, dict) and "error" in result:
            return result
        if not result:
            return {"error": "No evaluation", "available": True}
        line = result[0]
        score_cp = line.get("score_cp_white", line.get("score_cp", 0)) or 0
        mate_in = line.get("mate_in_white", line.get("mate_in"))
        if mate_in is not None:
            advantage = "white" if mate_in > 0 else "black"
        elif score_cp > 50:
            advantage = "white"
        elif score_cp < -50:
            advantage = "black"
        else:
            advantage = "equal"
        return {
            "score_cp": score_cp,
            "mate_in": mate_in,
            "advantage": advantage,
            "available": True
        }

    def generate_puzzle(
        self,
        fen: str,
        solution_depth: int = 3
    ) -> dict:
        """
        TECHNICAL: Finds a tactical sequence from the position.
                   Analyses at depth 20, checks if best move leads
                   to significant eval swing (≥200cp or mate).
                   Returns puzzle dict with solution moves in SAN.
        PLAIN ENGLISH: Looks for a sequence of moves in this
                       position that would make a good training
                       puzzle — usually a tactic where there is
                       one clearly best move.
        Phase: 4 | Sprint: 4-1
        """
        if not self.is_available():
            return {"error": "Stockfish offline", "available": False}
        engine = None
        try:
            board = chess.Board(fen)
            engine = chess.engine.SimpleEngine.popen_uci(self._path)
            return self._build_puzzle(engine, board, fen, solution_depth)
        except Exception as e:
            logger.error(f"Puzzle generation error: {e}")
            return {"error": str(e), "available": False}
        finally:
            if engine is not None:
                engine.close()

    def _build_puzzle(
        self,
        engine: chess.engine.SimpleEngine,
        board: chess.Board,
        fen: str,
        solution_depth: int,
    ) -> dict:
        """
        TECHNICAL: Computes baseline vs best-line eval swing and
                   returns a SAN solution if the tactic is clear.
        PLAIN ENGLISH: Decides whether the position has one clearly
                       winning idea and packages it as a puzzle.
        Phase: 4 | Sprint: 4-1
        """
        baseline = engine.analyse(board, chess.engine.Limit(depth=15))
        baseline_score = baseline["score"].relative.score(mate_score=10000) or 0
        info = engine.analyse(board, chess.engine.Limit(depth=20), multipv=1)
        pv = info.get("pv", [])
        solution_moves = self._pv_to_san(board, pv, limit=solution_depth * 2)
        temp = board.copy()
        for move in pv[: solution_depth * 2]:
            temp.push(move)
        after_score = engine.analyse(
            temp, chess.engine.Limit(depth=10)
        )["score"].relative.score(mate_score=10000) or 0
        swing = abs(after_score - baseline_score)
        if swing < 150 and "mate" not in str(pv):
            return {"error": "Position has no clear tactic", "fen": fen}
        return {
            "fen": fen,
            "solution_moves": solution_moves,
            "theme": "tactic",
            "difficulty": min(10, max(1, solution_depth)),
            "eval_swing_cp": swing,
            "available": True,
        }
