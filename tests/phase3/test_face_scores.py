"""Wave 1 tests for persistent face-score ingestion, retrieval, auth, and privacy."""

from __future__ import annotations

from backend.models.face_score import FaceScoreRecord
from backend.models.game import Game
from backend.services.auth_service import create_token_pair, hash_password
from backend.models.user import User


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


def test_face_scores_requires_auth(client):
    assert client.post(
        "/face-scores",
        json={"blinkRate": 15.0, "stressScore": 0.3, "focusScore": 0.8},
    ).status_code == 401
    assert client.get("/face-scores").status_code == 401


def test_face_scores_persists_and_returns_averages(client, db_session):
    user, headers = _create_user(db_session, "alice@example.com", "alice_fs")
    game = Game(user_id=user.id, platform="pgn", pgn="1. e4 e5 2. Nf3 Nc6 *")
    db_session.add(game)
    db_session.commit()
    db_session.refresh(game)

    r1 = client.post(
        "/face-scores",
        headers=headers,
        json={"gameId": str(game.id), "blinkRate": 12.0, "stressScore": 0.2, "focusScore": 0.9, "timestamp": 100.5},
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "success"
    assert isinstance(r1.json()["id"], int)

    r2 = client.post(
        "/face-scores",
        headers=headers,
        json={"gameId": str(game.id), "blinkRate": 20.0, "stressScore": 0.6, "focusScore": 0.5, "timestamp": 110.5},
    )
    assert r2.status_code == 200

    assert db_session.query(FaceScoreRecord).filter_by(user_id=user.id).count() == 2

    listing = client.get(f"/face-scores?gameId={game.id}", headers=headers)
    assert listing.status_code == 200
    body = listing.json()
    assert body["count"] == 2
    assert body["avgBlinkRate"] == 16.0
    assert body["avgStressScore"] == 0.4
    assert body["avgFocusScore"] == 0.7


def test_face_scores_rejects_raw_video_or_frame_fields(client, db_session):
    _, headers = _create_user(db_session, "privacy@example.com", "privacy_fs")
    resp = client.post(
        "/face-scores",
        headers=headers,
        json={"blinkRate": 15.0, "stressScore": 0.3, "focusScore": 0.8, "frameBase64": "AAAA"},
    )
    assert resp.status_code == 422


def test_face_scores_blocks_cross_user_game_id(client, db_session):
    alice, _ = _create_user(db_session, "a2@example.com", "alice2_fs")
    _, bob_headers = _create_user(db_session, "b2@example.com", "bob2_fs")
    game = Game(user_id=alice.id, platform="pgn", pgn="1. d4 d5 *")
    db_session.add(game)
    db_session.commit()
    db_session.refresh(game)

    post_res = client.post(
        "/face-scores",
        headers=bob_headers,
        json={"gameId": str(game.id), "blinkRate": 14.0, "stressScore": 0.4, "focusScore": 0.6},
    )
    assert post_res.status_code == 403

    get_res = client.get(f"/face-scores?gameId={game.id}", headers=bob_headers)
    assert get_res.status_code == 403
