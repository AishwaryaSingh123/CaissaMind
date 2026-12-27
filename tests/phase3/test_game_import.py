"""
TECHNICAL: Tests for backend.services.game_import_service covering Chess.com,
           Lichess endpoints (mocked) and database deduplication persistence.
PLAIN ENGLISH: Tests downloading and storing games from chess platforms.
Phase: 3 | Sprint: 9
"""
import pytest
from unittest.mock import patch, MagicMock
from backend.services.game_import_service import (
    fetch_chesscom_games,
    fetch_lichess_games,
    save_imported_games
)
from backend.models.game import Game
from backend.models.user import User


@pytest.mark.asyncio
async def test_fetch_chesscom_games_empty_on_error():
    with patch("httpx.AsyncClient.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_get.return_value = mock_resp
        games = await fetch_chesscom_games("nonexistent_user_12345")
        assert games == []


@pytest.mark.asyncio
async def test_fetch_chesscom_games_success():
    with patch("httpx.AsyncClient.get") as mock_get:
        # Mock archive list response
        archive_resp = MagicMock()
        archive_resp.status_code = 200
        archive_resp.json.return_value = {
            "archives": ["https://api.chess.com/pub/player/hikaru/games/2026/01"]
        }

        # Mock monthly games response
        games_resp = MagicMock()
        games_resp.status_code = 200
        games_resp.json.return_value = {
            "games": [{
                "url": "https://chess.com/game/live/1",
                "pgn": "1. e4 e5 1-0",
                "white": {"username": "Hikaru", "result": "win"},
                "black": {"username": "Opponent", "result": "resigned"}
            }]
        }

        mock_get.side_effect = [archive_resp, games_resp]

        games = await fetch_chesscom_games("hikaru", limit=5)
        assert len(games) == 1
        assert games[0]["white"] == "Hikaru"
        assert games[0]["black"] == "Opponent"


@pytest.mark.asyncio
async def test_fetch_lichess_games_empty_on_error():
    with patch("httpx.AsyncClient.get") as mock_get:
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_get.return_value = mock_resp
        games = await fetch_lichess_games("invalid_user_xyz")
        assert games == []


def test_save_imported_games_deduplication(db_session):
    user = User(username="chessfan", email="chessfan@example.com", hashed_password="pw")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    games_data = [
        {
            "external_id": "game_1",
            "pgn": "1. e4 e5 1-0",
            "white": "Player1",
            "black": "Player2",
            "result": "1-0"
        },
        {
            "external_id": "game_2",
            "pgn": "1. d4 d5 0-1",
            "white": "Player3",
            "black": "Player4",
            "result": "0-1"
        }
    ]

    saved = save_imported_games(db_session, user.id, "chess.com", games_data)
    assert len(saved) == 2

    # Save again with same external_id
    saved_again = save_imported_games(db_session, user.id, "chess.com", games_data)
    assert len(saved_again) == 0

    all_games = db_session.query(Game).filter(Game.user_id == user.id).all()
    assert len(all_games) == 2
