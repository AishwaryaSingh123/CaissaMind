"""
Coaching, Archetype, Opening Tree, and Multi-Agent AI Review router.

TECHNICAL: Exposes owner-scoped blind spots, archetype profile, relational
opening-tree + blunder lookups (replacing Neo4j), and rate-limited AI coaching
endpoints routed through LLMInputGuard + LLMOutputValidator + Qdrant RAG +
Redis response caching.

Wave: 3 | Gemini Flash multi-agent coaching & RAG
"""

from __future__ import annotations

import logging
from typing import Any

import chess
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.limiter import limiter
from backend.models.blind_spot import BlindSpotRecord
from backend.models.game import Game
from backend.models.user import User
from backend.services.auth_service import get_current_user
from backend.services.coaching_service import get_archetype_profile, run_coaching_pipeline
from backend.services.llm_client import LLMDisabledError
from backend.services.opening_tree_service import lookup_opening_tree

logger = logging.getLogger("caissaminds.coaching")
router = APIRouter(prefix="/coaching", tags=["coaching"])


class CoachingAskRequest(BaseModel):
    gameId: str | None = Field(default=None, max_length=64)
    userId: str | int | None = None
    moveNumber: int | None = Field(default=None, ge=1, le=500)
    userFen: str | None = Field(default=None, max_length=120)
    prompt: str = Field(..., min_length=1, max_length=1000)
    archetype: str | None = Field(default=None, max_length=40)


def _normalize_archetype_override(value: str | None) -> str | None:
    if not value:
        return None
    mapping = {
        "attacker": "Attacker",
        "positional": "Positional",
        "tactical": "Tactical",
        "universal": "Universal",
        "endgame_specialist": "Endgame Specialist",
    }
    return mapping.get(value.strip().lower(), value.strip())


@router.get("/blindspots/{user_id}")
def get_user_blind_spots(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Object-level authorized blind-spot list."""
    if user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view another user's blind spots.",
        )

    records = (
        db.query(BlindSpotRecord)
        .filter(BlindSpotRecord.user_id == user_id)
        .order_by(BlindSpotRecord.frequency_score.desc())
        .all()
    )

    return [
        {
            "id": r.id,
            "patternId": r.pattern_id,
            "title": r.title,
            "description": r.description,
            "frequencyScore": r.frequency_score,
            "frequencyPercent": int(round(r.frequency_score * 100)),
            "sampleFen": r.sample_fen,
            "suggestedFocusArea": r.suggested_focus or "Tactical Awareness",
        }
        for r in records
    ]


@router.get("/archetype/{user_id}")
def get_user_archetype(
    user_id: int,
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Returns the authenticated user's archetype and assigned champion coach."""
    if user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view another user's archetype.",
        )
    return get_archetype_profile(current_user.archetype)


@router.get("/opening-tree")
@limiter.limit("120/minute")
def get_opening_tree_endpoint(
    request: Request,
    fen: str = Query(..., max_length=120),
    maxDepth: int = Query(default=2, ge=0, le=5),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Looks up canonical opening node, transpositions, and current_user's blunders."""
    try:
        chess.Board(fen)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid FEN: {exc}") from exc
    return lookup_opening_tree(db, fen, current_user.id, max_depth=maxDepth)


def _handle_ask(
    payload: CoachingAskRequest,
    current_user: User,
    db: Session,
) -> dict[str, Any]:
    if payload.userId is not None and str(payload.userId) != str(current_user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot request coaching for another user.",
        )
    if payload.userFen:
        try:
            chess.Board(payload.userFen)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Invalid FEN: {exc}") from exc

    pgn_text: str | None = None
    if payload.gameId and payload.gameId.isdigit():
        game = db.query(Game).filter(Game.id == int(payload.gameId)).first()
        if game is not None:
            if game.user_id != current_user.id:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your game.")
            pgn_text = game.pgn

    try:
        return run_coaching_pipeline(
            db,
            current_user,
            payload.prompt,
            fen=payload.userFen,
            pgn=pgn_text,
            game_id=payload.gameId,
            archetype_override=_normalize_archetype_override(payload.archetype),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMDisabledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/ask")
@limiter.limit("30/minute")
def ask_coach_endpoint(
    request: Request,
    payload: CoachingAskRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Primary coaching endpoint expected by frontend/src/api/coaching.api.ts."""
    return _handle_ask(payload, current_user, db)


@router.post("/chat")
@limiter.limit("30/minute")
def chat_coach_endpoint(
    request: Request,
    payload: CoachingAskRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Alias for /coaching/ask."""
    return _handle_ask(payload, current_user, db)


def _handle_game_review(game_id: int, current_user: User, db: Session) -> dict[str, Any]:
    game = db.query(Game).filter(Game.id == game_id).first()
    if game is None:
        raise HTTPException(status_code=404, detail="Game not found.")
    if game.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="You are not authorized to review another user's game.")
    try:
        return run_coaching_pipeline(
            db,
            current_user,
            "Provide a concise post-game coaching summary highlighting key tactical and positional lessons.",
            pgn=game.pgn,
            game_id=str(game.id),
        )
    except LLMDisabledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/review/{game_id}")
@limiter.limit("20/minute")
def get_game_review_endpoint(
    request: Request,
    game_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Matches frontend/src/api/coaching.api.ts getGameReview()."""
    return _handle_game_review(game_id, current_user, db)


@router.post("/game-review/{game_id}")
@limiter.limit("20/minute")
def post_game_review_endpoint(
    request: Request,
    game_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """POST alias for generating a post-game AI coaching review."""
    return _handle_game_review(game_id, current_user, db)
