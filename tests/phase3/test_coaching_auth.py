"""Authorization tests for GET /coaching/blindspots/{user_id}."""

from __future__ import annotations

from backend.models.blind_spot import BlindSpotRecord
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


def test_blindspots_requires_valid_token(client, db_session) -> None:
    """Missing bearer token must return 401 even when a user exists in the database."""
    user, _ = _create_user_with_token(db_session, "seeded@example.com", "seeded_coach")
    response = client.get(f"/coaching/blindspots/{user.id}")
    assert response.status_code == 401


def test_blindspots_rejects_other_users_id(client, db_session) -> None:
    """Authenticated user requesting another user's ID must get 403."""
    _user_a, token_a = _create_user_with_token(db_session, "alice@example.com", "alice_coach")
    user_b, _token_b = _create_user_with_token(db_session, "bob@example.com", "bob_coach")

    db_session.add(
        BlindSpotRecord(
            user_id=user_b.id,
            pattern_id="back_rank",
            title="Back rank weakness",
            description="Missed back-rank mate threats.",
            frequency_score=0.75,
        )
    )
    db_session.commit()

    response = client.get(
        f"/coaching/blindspots/{user_b.id}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert response.status_code == 403


def test_blindspots_allows_own_user_id(client, db_session) -> None:
    """Authenticated user requesting their own ID gets 200 and only their records."""
    user_a, token_a = _create_user_with_token(db_session, "carol@example.com", "carol_coach")
    user_b, _token_b = _create_user_with_token(db_session, "dave@example.com", "dave_coach")

    db_session.add_all(
        [
            BlindSpotRecord(
                user_id=user_a.id,
                pattern_id="hanging_pieces",
                title="Hanging pieces",
                description="Left pieces undefended.",
                frequency_score=0.6,
            ),
            BlindSpotRecord(
                user_id=user_b.id,
                pattern_id="time_trouble",
                title="Time trouble",
                description="Blunders under 30 seconds.",
                frequency_score=0.9,
            ),
        ]
    )
    db_session.commit()

    response = client.get(
        f"/coaching/blindspots/{user_a.id}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    assert items[0]["patternId"] == "hanging_pieces"
