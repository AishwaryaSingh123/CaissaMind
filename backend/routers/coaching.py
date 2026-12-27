"""
Coaching & Blind Spot API router.

TECHNICAL: Exposes endpoints for retrieving diagnosed cognitive blind spots
           and weakness pattern statistics per user.
PLAIN ENGLISH: Provides endpoints for showing players what recurring mistakes
               the engine has detected in their games.
"""

from __future__ import annotations

import logging
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models.blind_spot import BlindSpotRecord
from backend.models.user import User
from backend.services.auth_service import get_current_user

logger = logging.getLogger("caissaminds.coaching")
router = APIRouter(prefix="/coaching", tags=["coaching"])


@router.get("/blindspots/{user_id}")
def get_user_blind_spots(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """
    TECHNICAL: Returns ordered cognitive blind spots for user_id.
               Object-level authorization: users may only access their own
               blind spots. Returns 403 for any other user_id.
    PLAIN ENGLISH: Gets your personalized list of detected chess weaknesses.
    """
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
