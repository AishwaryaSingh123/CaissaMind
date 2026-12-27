"""
Games router — game import, PGN upload, and game history endpoints.

TECHNICAL: FastAPI router for importing games from Chess.com/Lichess APIs,
uploading PGN text, and fetching user game history records.
All endpoints now require authentication. Object-level authorization
enforces that users can only read their own games (IDOR fix).

PLAIN ENGLISH: Endpoints for importing past games, uploading PGN files, and getting game lists.
               Every endpoint is locked to the logged-in user's own data only.

Phase: 3 | Sprint: 9-security | Author: Antigravity
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.limiter import limiter
from backend.models.game import Game, GameDetailResponse, GameListResponse, GameSummaryResponse
from backend.models.user import User
from backend.services.auth_service import get_current_user
from backend.services.game_import_service import fetch_chesscom_games, fetch_lichess_games, save_imported_games
from backend.services.pgn_service import parse_pgn_moves

router = APIRouter(prefix="/games", tags=["games"])

_MAX_PGN_BYTES = 500_000  # 500 KB — prevents payload-bomb attacks


class UploadPGNRequest(BaseModel):
    pgn: str = Field(
        min_length=1,
        max_length=_MAX_PGN_BYTES,
        description="Raw PGN text — max 500 KB",
    )


@router.post("/import/chesscom", response_model=list[GameSummaryResponse])
@limiter.limit("10/minute")
async def import_chesscom_endpoint(
    request: Request,
    username: str,
    limit: int = 10,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Game]:
    """
    TECHNICAL: Imports games from Chess.com API for current user.
               Rate-limited to 10/min per IP to prevent API abuse.
    PLAIN ENGLISH: Downloads recent games from Chess.com and saves them to your profile.
    """
    data = await fetch_chesscom_games(username, limit)
    return save_imported_games(db, current_user.id, "chesscom", data)


@router.post("/import/lichess", response_model=list[GameSummaryResponse])
@limiter.limit("10/minute")
async def import_lichess_endpoint(
    request: Request,
    username: str,
    limit: int = 10,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Game]:
    """
    TECHNICAL: Imports games from Lichess API for current user.
               Rate-limited to 10/min per IP.
    PLAIN ENGLISH: Downloads recent games from Lichess and saves them to your profile.
    """
    data = await fetch_lichess_games(username, limit)
    return save_imported_games(db, current_user.id, "lichess", data)


@router.post("/upload-pgn", response_model=GameSummaryResponse)
@limiter.limit("20/minute")
def upload_pgn_endpoint(
    request: Request,
    payload: UploadPGNRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Game:
    """
    TECHNICAL: Parses uploaded PGN (max 500 KB), verifies SAN notation,
               and saves Game record owned by current_user.
    PLAIN ENGLISH: Parses an uploaded PGN file and adds it to your account only.
    """
    try:
        headers_dict, _, _ = parse_pgn_moves(payload.pgn)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    game = Game(
        user_id=current_user.id,
        platform="upload",
        external_id=headers_dict.get("Site"),
        pgn=payload.pgn,
        white_player=headers_dict.get("White"),
        black_player=headers_dict.get("Black"),
        result=headers_dict.get("Result"),
    )
    db.add(game)
    db.commit()
    db.refresh(game)
    return game


@router.get("/user/{user_id}", response_model=GameListResponse)
def get_user_games_endpoint(
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    TECHNICAL: Fetches all games stored for user_id.
               Object-level authorization: users may only access their own
               game list. Returns 403 for any other user_id (IDOR fix).

    PLAIN ENGLISH: Returns your game list. You cannot read another player's games.
    """
    # IDOR fix — ownership check
    if user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view another user's games.",
        )
    games = db.query(Game).filter(Game.user_id == user_id).all()
    return {"games": games, "total": len(games)}


@router.get("/{game_id}", response_model=GameDetailResponse)
def get_game_by_id_endpoint(
    game_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Game:
    """
    TECHNICAL: Retrieves single Game database row by primary key.
               Object-level authorization: users may only access their own
               games. Returns 403 for another user's game.
    PLAIN ENGLISH: Loads full details and move notation for your game using its ID.
    """
    game = db.query(Game).filter(Game.id == game_id).first()
    if not game:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found")
    if game.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view another user's game.",
        )
    return game
