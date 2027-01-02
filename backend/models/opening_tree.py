"""
Opening tree and per-user blunder SQLAlchemy models.

TECHNICAL: Models chess opening positions as a canonical-FEN DAG supporting
transpositions without requiring a separate graph database (Neo4j). Uses
opening_nodes (materialized path compatible with PostgreSQL ltree),
opening_edges (parent->child SAN transitions), and opening_blunders
(per-user mistakes indexed on (user_id, node_id)).

PLAIN ENGLISH: Stores opening moves, transpositions, and where you tend to
blunder in each opening — all inside PostgreSQL / SQLite.

Wave: 3 | Replaces Neo4j for opening trees & blunders
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.postgres import Base


class OpeningNode(Base):
    """Canonical chess position node in the opening tree."""

    __tablename__ = "opening_nodes"
    __table_args__ = (
        Index("idx_opening_nodes_eco", "eco"),
        Index("idx_opening_nodes_path", "path"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    position_fen: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    eco: Mapped[str | None] = mapped_column(String(8), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, default="Starting Position")
    path: Mapped[str] = mapped_column(String(512), nullable=False, default="root")
    depth: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class OpeningEdge(Base):
    """Directed SAN move edge linking two canonical positions (handles transpositions)."""

    __tablename__ = "opening_edges"
    __table_args__ = (
        UniqueConstraint("parent_id", "san", name="uq_opening_edges_parent_san"),
        Index("idx_opening_edges_parent_games", "parent_id", "games_count"),
        Index("idx_opening_edges_child", "child_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    parent_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("opening_nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    child_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("opening_nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    san: Mapped[str] = mapped_column(String(16), nullable=False)
    games_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_eval_cp: Mapped[float | None] = mapped_column(Float, nullable=True)


class OpeningBlunder(Base):
    """Per-user blunder recorded at a specific opening tree node."""

    __tablename__ = "opening_blunders"
    __table_args__ = (
        Index("idx_opening_blunders_user_node", "user_id", "node_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    node_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("opening_nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    game_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("games.id", ondelete="SET NULL"),
        nullable=True,
    )
    blunder_move: Mapped[str] = mapped_column(String(16), nullable=False)
    best_move: Mapped[str] = mapped_column(String(16), nullable=False)
    eval_drop_cp: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
