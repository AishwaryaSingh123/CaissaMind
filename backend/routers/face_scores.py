"""
Face Scores router — privacy-safe MediaPipe stress and focus ingestion & lookup.

TECHNICAL: Persists browser-calculated blink rate, stress, and focus metrics
(never raw video/frames — extra fields forbidden) in face_scores table via
SQLAlchemy. Rate-limited via SlowAPI. Enforces strict Bearer JWT ownership.

PLAIN ENGLISH: Saves and retrieves your anonymized focus and stress scores
without ever sending camera video to the server.

Wave: 1 | DB persistence + owner-only GET
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.limiter import limiter
from backend.models.face_score import FaceScoreRecord
from backend.models.game import Game
from backend.models.user import User
from backend.services.auth_service import get_current_user

router = APIRouter(prefix="/face-scores", tags=["face-scores"])


class FaceScoreIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gameId: str | None = Field(default=None, max_length=64)
    blinkRate: float = Field(ge=0.0, le=200.0)
    stressScore: float = Field(ge=0.0, le=1.0)
    focusScore: float = Field(ge=0.0, le=1.0)
    timestamp: float | None = None


class FaceScoreIngestResponse(BaseModel):
    status: str
    id: int
    recordedAt: str


class FaceScoreItem(BaseModel):
    id: int
    gameId: str | None
    blinkRate: float
    stressScore: float
    focusScore: float
    timestamp: float | None
    recordedAt: str


class FaceScoreListResponse(BaseModel):
    scores: list[FaceScoreItem]
    count: int
    avgBlinkRate: float | None
    avgStressScore: float | None
    avgFocusScore: float | None


def _assert_game_ownership_if_numeric(db: Session, game_id: str | None, user_id: int) -> None:
    if not game_id or not game_id.isdigit():
        return
    game = db.query(Game).filter(Game.id == int(game_id)).first()
    if game is not None and game.user_id != user_id:
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to attach scores to another user's game.",
        )


@router.post("", response_model=FaceScoreIngestResponse)
@limiter.limit("60/minute")
def ingest_face_score_endpoint(
    request: Request,
    payload: FaceScoreIngestRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str | int]:
    """
    TECHNICAL: Validates and persists anonymized stress/focus/blink metrics for
               current_user. Rejects raw video/frame payloads via extra='forbid'.
    PLAIN ENGLISH: Records your focus and stress scores safely without saving video.
    """
    _assert_game_ownership_if_numeric(db, payload.gameId, current_user.id)

    now = datetime.now(timezone.utc)
    record = FaceScoreRecord(
        user_id=current_user.id,
        game_id=payload.gameId,
        blink_rate=payload.blinkRate,
        stress_score=payload.stressScore,
        focus_score=payload.focusScore,
        client_timestamp=payload.timestamp,
        recorded_at=now,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    return {
        "status": "success",
        "id": record.id,
        "recordedAt": record.recorded_at.isoformat(),
    }


@router.get("", response_model=FaceScoreListResponse)
@limiter.limit("120/minute")
def list_face_scores_endpoint(
    request: Request,
    gameId: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """
    TECHNICAL: Lists persisted face-score samples scoped strictly to current_user
               along with summary averages for post-game blunder correlation.
    PLAIN ENGLISH: Returns your saved stress and focus history for a game or account.
    """
    _assert_game_ownership_if_numeric(db, gameId, current_user.id)

    query = db.query(FaceScoreRecord).filter(FaceScoreRecord.user_id == current_user.id)
    if gameId is not None:
        query = query.filter(FaceScoreRecord.game_id == gameId)

    rows = query.order_by(desc(FaceScoreRecord.recorded_at), desc(FaceScoreRecord.id)).limit(limit).all()
    count = len(rows)
    items = [
        {
            "id": r.id,
            "gameId": r.game_id,
            "blinkRate": r.blink_rate,
            "stressScore": r.stress_score,
            "focusScore": r.focus_score,
            "timestamp": r.client_timestamp,
            "recordedAt": r.recorded_at.isoformat(),
        }
        for r in rows
    ]
    return {
        "scores": items,
        "count": count,
        "avgBlinkRate": round(sum(r.blink_rate for r in rows) / count, 4) if count else None,
        "avgStressScore": round(sum(r.stress_score for r in rows) / count, 4) if count else None,
        "avgFocusScore": round(sum(r.focus_score for r in rows) / count, 4) if count else None,
    }


@router.get("/correlation")
@limiter.limit("60/minute")
def face_score_blunder_correlation_endpoint(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """
    TECHNICAL: Summarizes the authenticated user's persisted stress/focus buckets
               alongside recorded OpeningBlunder counts and average eval drop.
    PLAIN ENGLISH: Shows whether your blunders spike when stress is high or focus drops.
    """
    from backend.models.opening_tree import OpeningBlunder

    rows = db.query(FaceScoreRecord).filter(FaceScoreRecord.user_id == current_user.id).all()
    buckets: dict[str, list[FaceScoreRecord]] = {"low": [], "moderate": [], "high": []}
    for r in rows:
        if r.stress_score < 0.35:
            buckets["low"].append(r)
        elif r.stress_score < 0.65:
            buckets["moderate"].append(r)
        else:
            buckets["high"].append(r)

    blunders = db.query(OpeningBlunder).filter(OpeningBlunder.user_id == current_user.id).all()
    blunder_count = len(blunders)
    avg_eval_drop = round(sum(b.eval_drop_cp for b in blunders) / blunder_count, 2) if blunder_count else 0.0

    # Game-level correlation for games that have both sensor samples and blunders
    by_game_stress: dict[str, list[float]] = {}
    for r in rows:
        if r.game_id and r.game_id.isdigit():
            by_game_stress.setdefault(r.game_id, []).append(r.stress_score)

    blunders_by_bucket = {"low": 0, "moderate": 0, "high": 0}
    for b in blunders:
        if b.game_id is None:
            continue
        stress_vals = by_game_stress.get(str(b.game_id))
        if not stress_vals:
            continue
        mean_stress = sum(stress_vals) / len(stress_vals)
        if mean_stress < 0.35:
            blunders_by_bucket["low"] += 1
        elif mean_stress < 0.65:
            blunders_by_bucket["moderate"] += 1
        else:
            blunders_by_bucket["high"] += 1

    return {
        "totalSamples": len(rows),
        "totalBlunders": blunder_count,
        "avgBlunderEvalDropCp": avg_eval_drop,
        "stressBuckets": {
            name: {
                "samples": len(items),
                "avgFocusScore": round(sum(i.focus_score for i in items) / len(items), 4) if items else None,
                "avgBlinkRate": round(sum(i.blink_rate for i in items) / len(items), 4) if items else None,
                "correlatedBlunders": blunders_by_bucket[name],
            }
            for name, items in buckets.items()
        },
    }
