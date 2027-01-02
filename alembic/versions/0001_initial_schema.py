"""Baseline schema migration for all CaissaMinds SQLAlchemy models.

The schema is written out in full and must stay as it is: a later model change
needs its own migration, not an edit here. Databases that the app created before
Alembic already have some or all of these tables, so existing ones are skipped.

Revision ID: 0001_initial_schema
Revises:
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())

    if "opening_nodes" not in existing:
        op.create_table(
            "opening_nodes",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("position_fen", sa.String(length=128), nullable=False),
            sa.Column("eco", sa.String(length=8), nullable=True),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("path", sa.String(length=512), nullable=False),
            sa.Column("depth", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("idx_opening_nodes_eco", "opening_nodes", ["eco"])
        op.create_index("idx_opening_nodes_path", "opening_nodes", ["path"])
        op.create_index("ix_opening_nodes_position_fen", "opening_nodes", ["position_fen"], unique=True)

    if "users" not in existing:
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("username", sa.String(length=64), nullable=False),
            sa.Column("hashed_password", sa.String(length=255), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("rating", sa.Integer(), nullable=False),
            sa.Column("archetype", sa.String(length=32), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("email"),
            sa.UniqueConstraint("username"),
        )
        op.create_index("idx_users_email", "users", ["email"])
        op.create_index("idx_users_username", "users", ["username"])

    if "blind_spots" not in existing:
        op.create_table(
            "blind_spots",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("pattern_id", sa.String(length=64), nullable=False),
            sa.Column("title", sa.String(length=128), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("frequency_score", sa.Float(), nullable=False),
            sa.Column("sample_fen", sa.String(length=128), nullable=True),
            sa.Column("suggested_focus", sa.String(length=128), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("idx_blind_spots_pattern_id", "blind_spots", ["pattern_id"])
        op.create_index("idx_blind_spots_user_id", "blind_spots", ["user_id"])

    if "face_scores" not in existing:
        op.create_table(
            "face_scores",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("game_id", sa.String(length=64), nullable=True),
            sa.Column("blink_rate", sa.Float(), nullable=False),
            sa.Column("stress_score", sa.Float(), nullable=False),
            sa.Column("focus_score", sa.Float(), nullable=False),
            sa.Column("client_timestamp", sa.Float(), nullable=True),
            sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("idx_face_scores_recorded_at", "face_scores", ["recorded_at"])
        op.create_index("idx_face_scores_user_game", "face_scores", ["user_id", "game_id"])
        op.create_index("ix_face_scores_game_id", "face_scores", ["game_id"])
        op.create_index("ix_face_scores_user_id", "face_scores", ["user_id"])

    if "games" not in existing:
        op.create_table(
            "games",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("platform", sa.String(length=32), nullable=False),
            sa.Column("external_id", sa.String(length=128), nullable=True),
            sa.Column("pgn", sa.Text(), nullable=False),
            sa.Column("white_player", sa.String(length=128), nullable=True),
            sa.Column("black_player", sa.String(length=128), nullable=True),
            sa.Column("result", sa.String(length=16), nullable=True),
            sa.Column("played_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("idx_games_platform_external_id", "games", ["platform", "external_id"])
        op.create_index("idx_games_played_at", "games", ["played_at"])
        op.create_index("idx_games_user_id", "games", ["user_id"])

    if "opening_edges" not in existing:
        op.create_table(
            "opening_edges",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("parent_id", sa.Integer(), nullable=False),
            sa.Column("child_id", sa.Integer(), nullable=False),
            sa.Column("san", sa.String(length=16), nullable=False),
            sa.Column("games_count", sa.Integer(), nullable=False),
            sa.Column("avg_eval_cp", sa.Float(), nullable=True),
            sa.ForeignKeyConstraint(["child_id"], ["opening_nodes.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["parent_id"], ["opening_nodes.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("parent_id", "san", name="uq_opening_edges_parent_san"),
        )
        op.create_index("idx_opening_edges_child", "opening_edges", ["child_id"])
        op.create_index("idx_opening_edges_parent_games", "opening_edges", ["parent_id", "games_count"])

    if "puzzles" not in existing:
        op.create_table(
            "puzzles",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=True),
            sa.Column("fen", sa.String(length=128), nullable=False),
            sa.Column("solution_san", sa.Text(), nullable=False),
            sa.Column("rating", sa.Integer(), nullable=False),
            sa.Column("theme", sa.String(length=64), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("idx_puzzles_theme", "puzzles", ["theme"])
        op.create_index("idx_puzzles_user_id", "puzzles", ["user_id"])

    if "game_sensors" not in existing:
        op.create_table(
            "game_sensors",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("game_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("avg_stress_score", sa.Float(), nullable=True),
            sa.Column("avg_focus_score", sa.Float(), nullable=True),
            sa.Column("peak_stress_move", sa.Integer(), nullable=True),
            sa.Column("gaze_events_total", sa.Integer(), nullable=True),
            sa.Column("off_board_glances", sa.Integer(), nullable=True),
            sa.Column("critical_sector_miss_rate", sa.Float(), nullable=True),
            sa.Column("tracking_mode", sa.String(length=16), nullable=True),
            sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_game_sensors_game_id", "game_sensors", ["game_id"])
        op.create_index("ix_game_sensors_user_id", "game_sensors", ["user_id"])

    if "moves" not in existing:
        op.create_table(
            "moves",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("game_id", sa.Integer(), nullable=False),
            sa.Column("move_number", sa.Integer(), nullable=False),
            sa.Column("san", sa.String(length=32), nullable=False),
            sa.Column("fen_before", sa.String(length=128), nullable=False),
            sa.Column("fen_after", sa.String(length=128), nullable=False),
            sa.Column("eval_cp", sa.Integer(), nullable=True),
            sa.Column("clock_seconds", sa.Float(), nullable=True),
            sa.ForeignKeyConstraint(["game_id"], ["games.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("idx_moves_game_id", "moves", ["game_id"])
        op.create_index("idx_moves_game_number", "moves", ["game_id", "move_number"])

    if "opening_blunders" not in existing:
        op.create_table(
            "opening_blunders",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("node_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("game_id", sa.Integer(), nullable=True),
            sa.Column("blunder_move", sa.String(length=16), nullable=False),
            sa.Column("best_move", sa.String(length=16), nullable=False),
            sa.Column("eval_drop_cp", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["node_id"], ["opening_nodes.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("idx_opening_blunders_user_node", "opening_blunders", ["user_id", "node_id"])


def downgrade() -> None:
    """Drops every table and all its data."""
    op.drop_table("opening_blunders")
    op.drop_table("moves")
    op.drop_table("game_sensors")
    op.drop_table("puzzles")
    op.drop_table("opening_edges")
    op.drop_table("games")
    op.drop_table("face_scores")
    op.drop_table("blind_spots")
    op.drop_table("users")
    op.drop_table("opening_nodes")
