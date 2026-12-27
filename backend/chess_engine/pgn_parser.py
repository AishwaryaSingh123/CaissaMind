"""
TECHNICAL: PGN (Portable Game Notation) parser that converts raw
           PGN text into structured game dicts. Enforces SAN on
           every move via SANValidator. Handles both single-game
           and multi-game PGN files. Extracts FEN positions after
           every move for blind spot analysis and RAG embedding.
PLAIN ENGLISH: Reads chess game files (PGN format) and converts
               them into a structured format the app can work with.
               Rejects any game containing incorrectly written moves.
               Also records the board position after every move
               so the app can analyse patterns across the whole game.
Phase: 4 | Sprint: 4-1
"""
import io
import logging
import chess
import chess.pgn
from backend.chess_engine.san_validator import SANValidator, SANValidationError

logger = logging.getLogger(__name__)


class PGNParseError(Exception):
    """
    TECHNICAL: Raised when a PGN game cannot be parsed due to
               illegal moves, malformed notation, or corruption.
    PLAIN ENGLISH: The error raised when a chess game file
                   cannot be read correctly.
    """
    pass


class PGNParser:
    """
    TECHNICAL: Wraps python-chess PGN reader with SAN enforcement
               and structured output. Tested against 1,000+ game
               seed dataset.
    PLAIN ENGLISH: Reads PGN chess game files and converts them
                   into structured data the app can use.
    """

    def __init__(self):
        """
        TECHNICAL: Initialises SANValidator for move verification.
        PLAIN ENGLISH: Sets up the PGN parser.
        Phase: 4 | Sprint: 4-1
        """
        self.san = SANValidator()

    def parse(self, pgn_text: str) -> list[dict]:
        """
        TECHNICAL: Parses raw PGN string containing one or more games.
                   Uses python-chess pgn.read_game() in a loop.
                   Validates every move through SANValidator.
                   Skips and logs games with illegal moves rather
                   than raising (to handle imperfect seed data).
        PLAIN ENGLISH: Reads one or more chess games from text and
                       returns them as structured data. Games with
                       incorrectly written moves are skipped with
                       a warning rather than crashing everything.
        Args:
            pgn_text: Raw PGN string (one or more games)
        Returns:
            List of game dicts
        Phase: 4 | Sprint: 4-1
        """
        games = []
        pgn_io = io.StringIO(pgn_text)

        while True:
            try:
                game = chess.pgn.read_game(pgn_io)
                if game is None:
                    break
                parsed = self._parse_single_game(game)
                if parsed:
                    games.append(parsed)
            except Exception as e:
                logger.warning(f"PGN parse error — skipping game: {e}")
                continue

        return games

    def parse_file(self, filepath: str) -> list[dict]:
        """
        TECHNICAL: Reads PGN file from disk and calls parse().
                   Handles UTF-8 and Latin-1 encodings (common in
                   older PGN files from chess databases).
        PLAIN ENGLISH: Reads a PGN file from the computer and
                       returns all the games inside it.
        Args:
            filepath: Absolute path to .pgn file
        Returns:
            List of game dicts
        Phase: 4 | Sprint: 4-1
        """
        for encoding in ("utf-8", "latin-1"):
            try:
                with open(filepath, encoding=encoding) as f:
                    return self.parse(f.read())
            except UnicodeDecodeError:
                continue
            except FileNotFoundError:
                raise PGNParseError(f"PGN file not found: {filepath}")
        raise PGNParseError(
            f"Could not decode PGN file with utf-8 or latin-1: {filepath}"
        )

    def extract_positions(self, pgn_game: dict) -> list[str]:
        """
        TECHNICAL: Replays moves from pgn_game dict on a Board
                   and records FEN string after each move.
                   Returns list of FEN strings (one per move).
        PLAIN ENGLISH: Returns a snapshot of the board position
                       after every move in the game. Used to find
                       patterns in what positions a player reaches.
        Args:
            pgn_game: Parsed game dict from parse() or parse_file()
        Returns:
            List of FEN strings, one per move
        Phase: 4 | Sprint: 4-1
        """
        positions = []
        board = chess.Board()
        for move_san in pgn_game.get("moves", []):
            try:
                self.san.validate(move_san, board.fen())
                board.push_san(move_san)
                positions.append(board.fen())
            except Exception:
                break
        return positions

    def _parse_single_game(self, game: chess.pgn.Game) -> dict | None:
        """
        TECHNICAL: Converts python-chess Game object to dict.
                   Extracts headers, move list in SAN, and opening
                   info. Returns None if game has no moves.
        PLAIN ENGLISH: Converts one chess game into a structured
                       format with player names, result, and moves.
        Phase: 4 | Sprint: 4-1
        """
        headers = game.headers
        board = game.board()
        moves = []

        for move in game.mainline_moves():
            try:
                san = self.san.to_san(board, move)
                moves.append(san)
                board.push(move)
            except Exception as e:
                logger.warning(
                    f"Skipping game — illegal move encountered: {e}"
                )
                return None

        if not moves:
            return None

        return {
            "white": headers.get("White", "Unknown"),
            "black": headers.get("Black", "Unknown"),
            "result": headers.get("Result", "*"),
            "date": headers.get("Date", ""),
            "event": headers.get("Event", ""),
            "opening_name": headers.get("Opening", ""),
            "eco": headers.get("ECO", ""),
            "moves": moves,
            "move_count": len(moves),
            "fen_positions": []  # populated lazily via extract_positions
        }
