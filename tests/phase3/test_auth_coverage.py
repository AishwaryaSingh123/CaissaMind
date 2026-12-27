"""Verify every protected backend route returns 401 without a token (with a seeded user)."""

from __future__ import annotations

from backend.models.game import Game
from backend.models.user import User
from backend.services.auth_service import hash_password


PROTECTED_REQUESTS = [
    ("GET", "/auth/me", None),
    ("POST", "/auth/logout", None),
    ("GET", "/coaching/blindspots/{user_id}", None),
    ("POST", "/face-scores", {"blinkRate": 15.0, "stressScore": 0.2, "focusScore": 0.8}),
    ("POST", "/games/import/chesscom?username=testuser", None),
    ("POST", "/games/import/lichess?username=testuser", None),
    ("POST", "/games/upload-pgn", {"pgn": "1. e4 e5 *"}),
    ("GET", "/games/user/{user_id}", None),
    ("GET", "/games/{game_id}", None),
    ("GET", "/puzzles/targeted", None),
    ("GET", "/puzzles/some-puzzle-id", None),
    ("POST", "/puzzles/some-puzzle-id/solve", {"moveSAN": "e4", "moveIndex": 0}),
    ("POST", "/rooms", {"timeControl": "5+0", "variant": "standard", "isPrivate": False}),
    ("POST", "/rooms/join", {"code": "ABCDEF", "asSpectator": False}),
    ("GET", "/rooms/code/ABCDEF", None),
    ("POST", "/rooms/room-id/leave", None),
    ("PATCH", "/rooms/room-id/settings", {"isPrivate": True}),
    ("POST", "/support/tickets", {"title": "Test ticket", "description": "Hello"}),
    ("GET", "/support/tickets", None),
    ("GET", "/support/tickets/00000000-0000-0000-0000-000000000000", None),
    ("POST", "/support/tickets/00000000-0000-0000-0000-000000000000/replies", {"message": "Hi"}),
]


def test_all_protected_routes_return_401_without_token_when_user_seeded(client, db_session, monkeypatch) -> None:
    """No APP_ENV fallback may allow unauthenticated access to any protected route."""
    monkeypatch.setenv("APP_ENV", "development")

    user = User(
        email="grandmaster@caissaminds.com",
        username="seeded_gm",
        hashed_password=hash_password("securepass123"),
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    game = Game(user_id=user.id, platform="upload", pgn="1. e4 e5 *", result="*")
    db_session.add(game)
    db_session.commit()
    db_session.refresh(game)

    for method, path_template, body in PROTECTED_REQUESTS:
        path = path_template.format(user_id=user.id, game_id=game.id)
        response = client.request(method, path, json=body)
        assert response.status_code == 401, (
            f"Expected 401 for unauthenticated {method} {path}, got {response.status_code}"
        )
