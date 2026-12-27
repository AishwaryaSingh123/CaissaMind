"""
TECHNICAL: Standard Algebraic Notation validator using python-chess.
           Enforces SAN format (e4, Nf3, O-O, Bxd5+, Qh4#) on
           every move string in the chess intelligence layer.
           Rejects long algebraic (e2e4), spoken form (knight f3),
           and illegal moves for the given position.
PLAIN ENGLISH: Makes sure every chess move written in the app
               uses the correct official notation and is actually
               a legal move in the position. For example it ensures
               moves are written as 'Nf3' not 'knight to f3' or
               'g1f3'. Illegal moves are rejected entirely.
Phase: 4 | Sprint: 4-1
"""
import re
import chess
from typing import Optional


class SANValidationError(Exception):
    """
    TECHNICAL: Raised when a move string fails SAN validation —
               either wrong format or illegal in the position.
    PLAIN ENGLISH: The error raised when a chess move is written
                   wrong or is not a legal move.
    """
    pass


class SANValidator:
    """
    TECHNICAL: Stateless validator for Standard Algebraic Notation.
               Uses python-chess Board for legal move verification.
    PLAIN ENGLISH: Checks that chess moves are written correctly
                   and are actually legal in the position.
    """

    LONG_ALGEBRAIC_RE = re.compile(
        r'^[a-h][1-8][a-h][1-8][qrbnQRBN]?$'
    )

    SPOKEN_KEYWORDS = [
        "knight", "bishop", "rook", "queen", "king", "pawn",
        " to ", "takes", "captures", " x "
    ]

    def validate(self, move: str, fen: str) -> bool:
        """
        TECHNICAL: Validates move string against position FEN.
                   Uses chess.Board.parse_san() which raises
                   ValueError on invalid SAN or illegal move.
                   Returns True if valid, raises SANValidationError
                   if not.
        PLAIN ENGLISH: Checks that a chess move is written in the
                       right format and is actually legal in the
                       position. Returns True if good, raises an
                       error if not.
        Args:
            move: Chess move string to validate (e.g. 'Nf3')
            fen: Position as FEN string
        Returns:
            True if move is valid SAN and legal
        Raises:
            SANValidationError: if move fails validation
        Phase: 4 | Sprint: 4-1
        """
        if self.is_long_algebraic(move):
            raise SANValidationError(
                f"Long algebraic notation rejected: '{move}'. "
                f"Use SAN format (e.g. 'e4' not 'e2e4')"
            )
        if self.is_spoken_form(move):
            raise SANValidationError(
                f"Spoken form rejected: '{move}'. "
                f"Use SAN format (e.g. 'Nf3' not 'knight to f3')"
            )
        try:
            board = chess.Board(fen)
            board.parse_san(move)
            return True
        except ValueError as e:
            raise SANValidationError(
                f"Invalid or illegal SAN move '{move}': {e}"
            )

    def normalize(self, move: str, fen: str) -> str:
        """
        TECHNICAL: Attempts to convert non-SAN formats to SAN.
                   Handles long algebraic (e2e4 → e4 or Ne4) by
                   parsing as UCI then converting to SAN.
                   Spoken form conversion is limited — returns
                   SANValidationError if it cannot safely convert.
        PLAIN ENGLISH: Tries to fix a move written in the wrong
                       format and return it in the correct format.
                       For example converts 'g1f3' to 'Nf3'.
        Args:
            move: Move string in any format
            fen: Position as FEN string
        Returns:
            Valid SAN string
        Raises:
            SANValidationError: if conversion is not possible
        Phase: 4 | Sprint: 4-1
        """
        # Already valid SAN?
        try:
            self.validate(move, fen)
            return move
        except SANValidationError:
            pass

        # Try long algebraic → SAN conversion
        if self.is_long_algebraic(move):
            try:
                board = chess.Board(fen)
                uci_move = chess.Move.from_uci(move)
                if uci_move in board.legal_moves:
                    san = board.san(uci_move)
                    return san
            except Exception:
                pass

        raise SANValidationError(
            f"Cannot normalize '{move}' to valid SAN "
            f"for position {fen}"
        )

    def validate_game(self, moves: list[str]) -> list[str]:
        """
        TECHNICAL: Validates an entire move list from the starting
                   position. Replays moves on a Board instance,
                   validating each in turn. Returns validated move
                   list. Raises SANValidationError with move index
                   on first failure.
        PLAIN ENGLISH: Checks a whole game's worth of moves to make
                       sure every single one is legal and correctly
                       written. Useful when importing PGN games.
        Args:
            moves: List of SAN move strings for a complete game
        Returns:
            The same list if all valid
        Raises:
            SANValidationError: with index of first invalid move
        Phase: 4 | Sprint: 4-1
        """
        board = chess.Board()
        validated = []
        for i, move in enumerate(moves):
            try:
                board.parse_san(move)
                board.push_san(move)
                validated.append(move)
            except ValueError as e:
                raise SANValidationError(
                    f"Invalid move at index {i}: '{move}' — {e}"
                )
        return validated

    def is_long_algebraic(self, move: str) -> bool:
        """
        TECHNICAL: Detects long algebraic format using regex.
                   Pattern: [a-h][1-8][a-h][1-8] with optional
                   promotion piece.
        PLAIN ENGLISH: Checks if the move is in the wrong format
                       that uses start and end squares (e.g. e2e4)
                       instead of the correct SAN format (e4).
        Phase: 4 | Sprint: 4-1
        """
        return bool(self.LONG_ALGEBRAIC_RE.match(move.strip()))

    def is_spoken_form(self, move: str) -> bool:
        """
        TECHNICAL: Detects spoken/natural language move descriptions
                   by checking for piece name keywords.
        PLAIN ENGLISH: Checks if the move is written as plain
                       English (e.g. 'knight to f3') which is
                       not the correct format.
        Phase: 4 | Sprint: 4-1
        """
        move_lower = move.lower()
        return any(kw in move_lower for kw in self.SPOKEN_KEYWORDS)

    def to_san(self, board: chess.Board, move: chess.Move) -> str:
        """
        TECHNICAL: Converts a python-chess Move to SAN and validates
                   it against the current board FEN before return.
        PLAIN ENGLISH: Turns an internal engine move into official
                       chess notation and double-checks it.
        Phase: 4 | Sprint: 4-1
        """
        san = board.san(move)
        self.validate(san, board.fen())
        return san
