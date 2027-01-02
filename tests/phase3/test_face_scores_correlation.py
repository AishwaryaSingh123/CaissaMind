"""Wave 4 tests for face-score vs. blunder correlation endpoint."""

from __future__ import annotations

from backend.models.face_score import FaceScoreRecord
from backend.models.game import Game
from backend.models.opening_tree import OpeningBlunder
from backend.models.user import User
from backend.services.auth_service import create_token_pair, hash_password
from backend.services.opening_tree_service import get_or_create_node


def _create_user(db_session, email: str, username: str) -> tuple[User, dict[str, str]]:
    user = User(
        email=email,
        username=username,
        hashed_password=hash_password("StrongTestPass!123"),
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    tokens = create_token_pair(user.id)
    return user, {"Authorization": f"Bearer {tokens.access_token}"}


def test_correlation_requires_auth(client):
    assert client.get("/face-scores/correlation").status_code == 401


def test_correlation_buckets_stress_and_blunders_per_user(client, db_session):
    alice, alice_hdrs = _create_user(db_session, "corr_a@example.com", "corr_alice")
    _, bob_hdrs = _create_user(db_session, "corr_b@example.com", "corr_bob")

    g_calm = Game(user_id=alice.id, platform="pgn", pgn="1. e4 e5 *")
    g_stress = Game(user_id=alice.id, platform="pgn", pgn="1. d4 d5 *")
    db_session.add_all([g_calm, g_stress])
    db_session.commit()
    db_session.refresh(g_calm)
    db_session.refresh(g_stress)

    db_session.add_all(
        [
            FaceScoreRecord(user_id=alice.id, game_id=str(g_calm.id), blink_rate=13.0, stress_score=0.2, focus_score=0.9),
            FaceScoreRecord(user_id=alice.id, game_id=str(g_stress.id), blink_rate=28.0, stress_score=0.82, focus_score=0.4),
        ]
    )
    node = get_or_create_node(db_session, "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")
    db_session.add_all(
        [
            OpeningBlunder(node_id=node.id, user_id=alice.id, game_id=g_stress.id, blunder_move="f3", best_move="e4", eval_drop_cp=150),
            OpeningBlunder(node_id=node.id, user_id=alice.id, game_id=g_stress.id, blunder_move="g4", best_move="d4", eval_drop_cp=250),
        ]
    )
    db_session.commit()

    res = client.get("/face-scores/correlation", headers=alice_hdrs)
    assert res.status_code == 200
    body = res.json()
    assert body["totalSamples"] == 2
    assert body["totalBlunders"] == 2
    assert body["avgBlunderEvalDropCp"] == 200.0
    assert body["stressBuckets"]["low"]["samples"] == 1
    assert body["stressBuckets"]["low"]["correlatedBlunders"] == 0
    assert body["stressBuckets"]["high"]["samples"] == 1
    assert body["stressBuckets"]["high"]["correlatedBlunders"] == 2

    # Bob sees strictly empty data
    bob_body = client.get("/face-scores/correlation", headers=bob_hdrs).json()
    assert bob_body["totalSamples"] == 0
    assert bob_body["totalBlunders"] == 0
