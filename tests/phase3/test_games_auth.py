"""Authorization tests for GET /games/{game_id}."""

from __future__ import annotations

from backend.models.game import Game
from backend.models.user import User
from backend.services.auth_service import create_access_token, hash_password


def _create_user_with_token(db_session, email: str, username: str) -> tuple[User, str]:
    user = User(
        email=email,
        username=username,
        hashed_password=hash_password("securepass123"),
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user, create_access_token(user.id)


def _create_game(db_session, user_id: int, pgn: str = "1. e4 e5 1/2-1/2") -> Game:
    game = Game(user_id=user_id, platform="upload", pgn=pgn, result="1/2-1/2")
    db_session.add(game)
    db_session.commit()
    db_session.refresh(game)
    return game


def test_get_game_by_id_requires_valid_token(client, db_session) -> None:
    """Missing bearer token must return 401."""
    owner, _ = _create_user_with_token(db_session, "game_owner1@example.com", "game_owner1")
    game = _create_game(db_session, owner.id)

    response = client.get(f"/games/{game.id}")
    assert response.status_code == 401


def test_get_game_by_id_rejects_other_user(client, db_session) -> None:
    """Authenticated user requesting another user's game must get 403."""
    owner, _ = _create_user_with_token(db_session, "game_owner2@example.com", "game_owner2")
    _, other_token = _create_user_with_token(db_session, "game_other2@example.com", "game_other2")
    game = _create_game(db_session, owner.id)

    response = client.get(
        f"/games/{game.id}",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert response.status_code == 403


def test_get_game_by_id_allows_owner(client, db_session) -> None:
    """Owner requesting their own game gets 200 with full game details."""
    owner, owner_token = _create_user_with_token(db_session, "game_owner3@example.com", "game_owner3")
    game = _create_game(db_session, owner.id, pgn="1. d4 d5 2. c4 e6 *")

    response = client.get(
        f"/games/{game.id}",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == game.id
    assert body["pgn"] == "1. d4 d5 2. c4 e6 *"
