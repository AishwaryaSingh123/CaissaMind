"""
Face score time-series SQLAlchemy model.

TECHNICAL: Persists browser-computed, privacy-safe MediaPipe stress, focus, and
blink-rate readings (never raw video or image frames) per authenticated user and
optional gameId. Linked to users via user_id FK.

PLAIN ENGLISH: Saves anonymized focus/stress readings sent by the browser so
post-game analysis can correlate blunders with focus and stress levels.

Wave: 1 | Performance-first persistence
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.postgres import Base


class FaceScoreRecord(Base):
    """ORM record for one aggregated browser face-analysis sample."""

    __tablename__ = "face_scores"
    __table_args__ = (
        Index("idx_face_scores_user_game", "user_id", "game_id"),
        Index("idx_face_scores_recorded_at", "recorded_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    game_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    blink_rate: Mapped[float] = mapped_column(Float, nullable=False)
    stress_score: Mapped[float] = mapped_column(Float, nullable=False)
    focus_score: Mapped[float] = mapped_column(Float, nullable=False)
    client_timestamp: Mapped[float | None] = mapped_column(Float, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
