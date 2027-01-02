"""Baseline schema migration for all CaissaMinds SQLAlchemy models.

Revision ID: 0001_initial_schema
Revises:
"""

from __future__ import annotations

from alembic import op

from backend.database.postgres import Base
from backend.models import (  # noqa: F401
    blind_spot,
    face_score,
    game,
    game_sensors,
    move,
    opening_tree,
    puzzle,
    room,
    user,
)

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, checkfirst=True)
