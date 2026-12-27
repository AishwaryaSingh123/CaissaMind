"""Idempotently add clearly marked sample master-game records to player accounts.

Each saved PGN assigns the account owner to the side played by that master, so
the normal game, dashboard, and profile analysis endpoints can read real moves.
The original public-study source is retained in the PGN headers.
"""

from __future__ import annotations

import logging
import random
from itertools import permutations
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from backend.models.game import Game
from backend.models.user import User
from backend.services.pgn_service import parse_pgn_moves

logger = logging.getLogger("caissaminds.sample_games")

# Mainline scores copied from the linked public Lichess studies. These are
# complete game scores, not invented continuations or alternate lines.
MASTER_GAMES = [
    {
        "key": "kasparov-topalov-1999", "white": "Garry Kasparov", "black": "Veselin Topalov",
        "event": "Hoogovens, Wijk aan Zee 1999", "opening": "Pirc Defense", "result": "1-0",
        "source": "https://lichess.org/study/GqCCsdIn/Ty8cEsBP",
        "moves": "1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Be3 Bg7 5. Qd2 c6 6. f3 b5 7. Nge2 Nbd7 8. Bh6 Bxh6 9. Qxh6 Bb7 10. a3 e5 11. O-O-O Qe7 12. Kb1 a6 13. Nc1 O-O-O 14. Nb3 exd4 15. Rxd4 c5 16. Rd1 Nb6 17. g3 Kb8 18. Na5 Ba8 19. Bh3 d5 20. Qf4+ Ka7 21. Rhe1 d4 22. Nd5 Nbxd5 23. exd5 Qd6 24. Rxd4 cxd4 25. Re7+ Kb6 26. Qxd4+ Kxa5 27. b4+ Ka4 28. Qc3 Qxd5 29. Ra7 Bb7 30. Rxb7 Qc4 31. Qxf6 Kxa3 32. Qxa6+ Kxb4 33. c3+ Kxc3 34. Qa1+ Kd2 35. Qb2+ Kd1 36. Bf1 Rd2 37. Rd7 Rxd7 38. Bxc4 bxc4 39. Qxh8 Rd3 40. Qa8 c3 41. Qa4+ Ke1 42. f4 f5 43. Kc1 Rd2 44. Qa7",
    },
    {
        "key": "botvinnik-tal-1960-g6", "white": "Mikhail Botvinnik", "black": "Mikhail Tal",
        "event": "World Championship, Moscow 1960, Game 6", "opening": "King's Indian Defense", "result": "0-1",
        "source": "https://lichess.org/study/gIQYxy2h/yTm6ibUU",
        "moves": "1. c4 Nf6 2. Nf3 g6 3. g3 Bg7 4. Bg2 O-O 5. d4 d6 6. Nc3 Nbd7 7. O-O e5 8. e4 c6 9. h3 Qb6 10. d5 cxd5 11. cxd5 Nc5 12. Ne1 Bd7 13. Nd3 Nxd3 14. Qxd3 Rfc8 15. Rb1 Nh5 16. Be3 Qb4 17. Qe2 Rc4 18. Rfc1 Rac8 19. Kh2 f5 20. exf5 Bxf5 21. Ra1 Nf4 22. gxf4 exf4 23. Bd2 Qxb2 24. Rab1 f3 25. Rxb2 fxe2 26. Rb3 Rd4 27. Be1 Be5+ 28. Kg1 Bf4 29. Nxe2 Rxc1 30. Nxd4 Rxe1+ 31. Bf1 Be4 32. Ne2 Be5 33. f4 Bf6 34. Rxb7 Bxd5 35. Rc7 Bxa2 36. Rxa7 Bc4 37. Ra8+ Kf7 38. Ra7+ Ke6 39. Ra3 d5 40. Kf2 Bh4+ 41. Kg2 Kd6 42. Ng3 Bxg3 43. Bxc4 dxc4 44. Kxg3 Kd5 45. Ra7 c3 46. Rc7 Kd4 47. Rd7+",
    },
    {
        "key": "morphy-opera-1858", "white": "Paul Morphy", "black": "Duke Karl / Count Isouard",
        "event": "Morphy's Opera Game, Paris 1858", "opening": "Philidor Defense", "result": "1-0",
        "source": "https://lichess.org/study/embed/aVdQHxwx/jHDna5ZE",
        "moves": "1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5 6. Bc4 Nf6 7. Qb3 Qe7 8. Nc3 c6 9. Bg5 b5 10. Nxb5 cxb5 11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7 14. Rd1 Qe6 15. Bxd7+ Nxd7 16. Qb8+ Nxb8 17. Rd8#",
    },
    {
        "key": "fischer-byrne-1956", "white": "Donald Byrne", "black": "Bobby Fischer",
        "event": "Rosenwald Memorial, New York 1956", "opening": "Grünfeld Defense", "result": "0-1",
        "source": "https://lichess.org/study/zpKQ9toQ/tOrDUlmf",
        "moves": "1. Nf3 Nf6 2. c4 g6 3. Nc3 Bg7 4. d4 O-O 5. Bf4 d5 6. Qb3 dxc4 7. Qxc4 c6 8. e4 Nbd7 9. Rd1 Nb6 10. Qc5 Bg4 11. Bg5 Na4 12. Qa3 Nxc3 13. bxc3 Nxe4 14. Bxe7 Qb6 15. Bc4 Nxc3 16. Bc5 Rfe8+ 17. Kf1 Be6 18. Bxb6 Bxc4+ 19. Kg1 Ne2+ 20. Kf1 Nxd4+ 21. Kg1 Ne2+ 22. Kf1 Nc3+ 23. Kg1 axb6 24. Qb4 Ra4 25. Qxb6 Nxd1 26. h3 Rxa2 27. Kh2 Nxf2 28. Re1 Rxe1 29. Qd8+ Bf8 30. Nxe1 Bd5 31. Nf3 Ne4 32. Qb8 b5 33. h4 h5 34. Ne5 Kg7 35. Kg1 Bc5+ 36. Kf1 Ng3+ 37. Ke1 Bb4+ 38. Kd1 Bb3+ 39. Kc1 Ne2+ 40. Kb1 Nc3+ 41. Kc1 Rc2#",
    },
    {
        "key": "anand-kasparov-1995-g14", "white": "Garry Kasparov", "black": "Viswanathan Anand",
        "event": "PCA World Championship, New York 1995, Game 14", "opening": "Scandinavian Defense", "result": "1-0",
        "source": "https://lichess.org/study/jJimjYna/FAmMaiUb",
        "moves": "1. e4 d5 2. exd5 Qxd5 3. Nc3 Qa5 4. d4 Nf6 5. Nf3 c6 6. Ne5 Be6 7. Bd3 Nbd7 8. f4 g6 9. O-O Bg7 10. Kh1 Bf5 11. Bc4 e6 12. Be2 h5 13. Be3 Rd8 14. Bg1 O-O 15. Bf3 Nd5 16. Nxd5 exd5 17. Bf2 Qc7 18. Rc1 f6 19. Nd3 Rfe8 20. b3 Nb6 21. a4 Nc8 22. c4 Qf7 23. a5 Bf8 24. cxd5 cxd5 25. Bh4 Nd6 26. a6 b6 27. Ne5 Qe6 28. g4 hxg4 29. Nxg4 Bg7 30. Rc7 Ne4 31. Ne3 Bh3 32. Rg1 g5 33. Bg4 Bxg4 34. Qxg4 Qxg4 35. Rxg4 Nd6 36. Bf2 Nb5 37. Rb7 Re4 38. f5 Rxg4 39. Nxg4 Rc8 40. Rd7 Rc2 41. Rxd5",
    },
    {
        "key": "anderssen-kieseritzky-1851", "white": "Adolf Anderssen", "black": "Lionel Kieseritzky",
        "event": "The Immortal Game, London 1851", "opening": "King's Gambit", "result": "1-0",
        "source": "https://lichess.org/study/agESaWbF/cScPsrC4",
        "moves": "1. e4 e5 2. f4 exf4 3. Bc4 Qh4+ 4. Kf1 b5 5. Bxb5 Nf6 6. Nf3 Qh6 7. d3 Nh5 8. Nh4 Qg5 9. Nf5 c6 10. g4 Nf6 11. Rg1 cxb5 12. h4 Qg6 13. h5 Qg5 14. Qf3 Ng8 15. Bxf4 Qf6 16. Nc3 Bc5 17. Nd5 Qxb2 18. Bd6 Bxg1 19. e5 Qxa1+ 20. Ke2 Na6 21. Nxg7+ Kd8 22. Qf6+ Nxf6 23. Be7#",
    },
]
MASTER_GAME_SETS = tuple(permutations(MASTER_GAMES, 5))
SAMPLE_PLATFORM = "public-master-sample"
SAMPLE_VERSION = "public-master-sample-v2"


def _pgn_for_user(template: dict[str, str], user: User, player_is_white: bool, played_at: datetime) -> tuple[str, str, str, str]:
    opponent = template["black"] if player_is_white else template["white"]
    white = user.username if player_is_white else opponent
    black = opponent if player_is_white else user.username
    result = template["result"]
    date_tag = played_at.strftime("%Y.%m.%d")
    headers = [
        '[Event "Sample match from a public master game"]',
        '[Site "Local CaissaMinds demo history"]',
        f'[Date "{date_tag}"]',
        '[Round "-"]',
        f'[White "{white}"]',
        f'[Black "{black}"]',
        f'[Result "{result}"]',
        f'[Opening "{template["opening"]}"]',
        f'[Source "{template["source"]}"]',
        f'[SampleProfile "account-{user.id}"]',
        f'[Annotator "Move score: {template["event"]}; sample record"]',
    ]
    pgn = "\n".join(headers) + "\n\n" + template["moves"] + " " + result
    return pgn, white, black, result


def ensure_sample_games(db: Session, user: User) -> int:
    """Add one deterministic, per-user sample set without touching real games."""
    marker = f"{SAMPLE_VERSION}:{user.id}:"
    if db.query(Game.id).filter(Game.user_id == user.id, Game.external_id.like(f"{marker}%")).first():
        return 0

    rng = random.Random(f"caissaminds-public-games-{user.id}")
    # Each of the first 720 account IDs gets a distinct ordered five-game set.
    # The account marker in each PGN keeps records distinct beyond that range.
    selected = MASTER_GAME_SETS[(max(1, user.id) - 1) % len(MASTER_GAME_SETS)]
    now = datetime.now(timezone.utc)
    added: list[Game] = []
    for index, template in enumerate(selected):
        player_is_white = bool(rng.getrandbits(1))
        days_ago = rng.randint(0, 6) if index < 4 else rng.randint(21, 180)
        played_at = now - timedelta(days=days_ago)
        pgn, white, black, result = _pgn_for_user(template, user, player_is_white, played_at)
        parse_pgn_moves(pgn)  # reject any malformed source score before persisting
        added.append(Game(
            user_id=user.id,
            platform=SAMPLE_PLATFORM,
            external_id=f"{marker}{template['key']}:{index}",
            pgn=pgn,
            white_player=white,
            black_player=black,
            result=result,
            played_at=played_at,
            created_at=played_at,
        ))

    # Replace only the older sample rows created by this service; actual user
    # uploads/imports and all other game history stay untouched.
    previous = db.query(Game).filter(
        Game.user_id == user.id,
        Game.platform == SAMPLE_PLATFORM,
        Game.external_id.like(f"public-master-sample:{user.id}:%"),
    ).all()
    for old_game in previous:
        db.delete(old_game)
    db.add_all(added)
    db.commit()
    logger.info("Added %d public master-game samples for user_id=%s", len(added), user.id)
    return len(added)


def ensure_sample_games_for_all_users(db: Session) -> int:
    """Idempotently populate every existing profile while preserving its games."""
    total = 0
    for user in db.query(User).order_by(User.id).all():
        try:
            total += ensure_sample_games(db, user)
        except Exception:
            db.rollback()
            logger.exception("Could not add sample game history for user_id=%s", user.id)
    return total
