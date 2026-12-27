"""
Puzzles router — targeted puzzle fetch and solution submission endpoints.

TECHNICAL: Endpoints for generating targeted tactical puzzles based on detected user
blind spot patterns and verifying user solution move attempts in SAN notation.
All endpoints are rate-limited via SlowAPI; /official/daily is public (30/minute)
while all other puzzle endpoints require Bearer authentication.

PLAIN ENGLISH: Fetches custom puzzles to practice your weak areas and checks your move answers.
               The daily puzzle is public and rate-limited; other endpoints require login.

Phase: 3 | Sprint: 9-security
"""

from __future__ import annotations

from typing import Any
import chess

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.limiter import limiter
from backend.models.puzzle import PuzzleResponse, PuzzleSolveRequest, PuzzleSolveResponse
from backend.models.user import User
from backend.services.auth_service import get_current_user

router = APIRouter(prefix="/puzzles", tags=["puzzles"])


from backend.services.official_puzzle_service import (
    OFFICIAL_LICHESS_PUZZLE_BANK,
    get_targeted_puzzles_for_user,
    fetch_lichess_daily_puzzle,
    prepare_puzzle_for_player,
)

@router.get("/targeted", response_model=list[PuzzleResponse])
@limiter.limit("30/minute")
def get_targeted_puzzles_endpoint(
    request: Request,
    userId: int | None = None,
    count: int = Query(default=5, ge=1, le=20),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """
    TECHNICAL: Returns count targeted tactics puzzles from the official Lichess puzzle database
               matched against user rating and cognitive blind spot themes.
    PLAIN ENGLISH: Gets tactical puzzles from the official database matching your current skill level.
    """
    if userId is not None and userId != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view another user's targeted puzzles.",
        )

    return get_targeted_puzzles_for_user(user_rating=current_user.rating or 1500, count=count)


@router.get("/official/daily")
@limiter.limit("30/minute")
async def get_daily_official_puzzle_endpoint(request: Request) -> dict[str, Any]:
    """
    TECHNICAL: Fetches today's live official Daily Puzzle from the Lichess Open Database API.
    PLAIN ENGLISH: Retrieves the official daily chess puzzle directly from Lichess.
    """
    puzzle = await fetch_lichess_daily_puzzle()
    if puzzle:
        prepared = prepare_puzzle_for_player(puzzle)
        if prepared:
            return prepared
    # Return a verified player-to-move puzzle if the live source is unavailable.
    return get_targeted_puzzles_for_user(user_rating=1500, count=1)[0]


@router.post("/{puzzle_id}/solve", response_model=PuzzleSolveResponse)
@limiter.limit("60/minute")
def solve_puzzle_endpoint(
    request: Request,
    puzzle_id: str,
    payload: PuzzleSolveRequest,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """
    TECHNICAL: Validates user submitted move in SAN notation against expected puzzle solution.
               Rate-limited to 60/min.
    PLAIN ENGLISH: Checks if your puzzle move attempt is correct.
    """
    if not payload.moveSAN or len(payload.moveSAN) > 10:
        return {
            "correct": False,
            "explanation": "Invalid move format.",
            "newRating": current_user.rating,
        }
    raw_puzzle = next(
        (item for item in OFFICIAL_LICHESS_PUZZLE_BANK if item["puzzleId"] == puzzle_id),
        None,
    )
    puzzle = prepare_puzzle_for_player(raw_puzzle) if raw_puzzle else None
    if puzzle is None or payload.moveIndex >= len(puzzle["solutionSAN"]):
        return {
            "correct": False,
            "explanation": "Puzzle or solution step not found.",
            "newRating": current_user.rating,
        }
    board = chess.Board(puzzle["fen"])
    try:
        for san in puzzle["solutionSAN"][: payload.moveIndex]:
            board.push_san(san)
        played_move = board.parse_san(payload.moveSAN)
        expected_move = board.parse_san(puzzle["solutionSAN"][payload.moveIndex])
        is_correct = played_move == expected_move
    except (ValueError, chess.InvalidMoveError, chess.IllegalMoveError, chess.AmbiguousMoveError):
        is_correct = False
    return {
        "correct": is_correct,
        "explanation": (
            "Correct move." if is_correct else "That move does not solve this puzzle step."
        ),
        "newRating": (current_user.rating or 1500) + 10 if is_correct else current_user.rating,
    }


@router.get("/{puzzle_id}", response_model=PuzzleResponse)
@limiter.limit("60/minute")
def get_puzzle_by_id_endpoint(
    request: Request,
    puzzle_id: str,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """
    TECHNICAL: Returns metadata for a single puzzle by puzzle_id.
               Requires authentication.
    PLAIN ENGLISH: Gets details for one specific puzzle.
    """
    raw_match = next((p for p in OFFICIAL_LICHESS_PUZZLE_BANK if p["puzzleId"] == puzzle_id), None)
    match = prepare_puzzle_for_player(raw_match) if raw_match else None
    if match:
        return match
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Puzzle not found.")
