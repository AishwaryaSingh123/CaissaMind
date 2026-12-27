"""
TECHNICAL: Seeds distinct games, ratings, archetypes, and cognitive blind spots
           for demo player accounts (Grandmaster, Alice, Bob, DemoUser).
           Allows dynamic per-user match histories and coaching weakness diagnostics.
PLAIN ENGLISH: Populates realistic, unique chess games and weakness patterns
               for all 4 demo player accounts so they each have individual data.
Phase: 3 | Sprint: 9-coaching | Author: Antigravity
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta
from sqlalchemy.orm import Session

from backend.database import get_db, SessionLocal
from backend.models.user import User
from backend.models.game import Game
from backend.models.blind_spot import BlindSpotRecord
from backend.services.auth_service import hash_password

logger = logging.getLogger("caissaminds.seed")


DEMO_ACCOUNTS = {
    "grandmaster@caissaminds.com": {
        "username": "Grandmaster_Steve",
        "password": "Password123!",
        "rating": 2480,
        "archetype": "Attacker",
        "games": [
            {
                "white": "Grandmaster_Steve",
                "black": "Magnus_Bot (2850)",
                "result": "1-0",
                "platform": "Master Match",
                "opening": "Sicilian Defense: Najdorf",
                "pgn": "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 6. Bg5 e6 7. f4 Qb6 8. Qd2 Qxb2 9. Rb1 Qa3 10. f5 Nc6 11. fxe6 fxe6 12. Nxc6 bxc6 13. e5 dxe5 14. Bxf6 gxf6 15. Ne4 Be7 16. Be2 h5 17. Rb3 Qa4 18. c4 f5 19. O-O fxe4 20. Qd1 Bc5+ 21. Kh1 Ke7 22. Qc1 Kd7 23. Rf7+ Be7 24. Qg5 Re8 25. Qd2+ Kc7 26. c5 Qd4 27. Qa5+ Kd7 28. Rb1 1-0",
                "days_ago": 1,
            },
            {
                "white": "Hikaru_Blitz (2820)",
                "black": "Grandmaster_Steve",
                "result": "1/2-1/2",
                "platform": "Arena Blitz",
                "opening": "King's Indian: Mar del Plata",
                "pgn": "1. d4 Nf6 2. c4 g6 3. Nc3 Bg7 4. e4 d6 5. Nf3 O-O 6. Be2 e5 7. O-O Nc6 8. d5 Ne7 9. Ne1 Nd7 10. Be3 f5 11. f3 f4 12. Bf2 g5 13. Rc1 Ng6 14. c5 Nxc5 15. b4 Na6 16. Nd3 Rf7 17. a4 h5 18. Nb5 b6 19. Kh1 Bf8 20. Rg1 Rg7 21. g3 fxg3 22. Rxg3 Nf4 23. Nxf4 exf4 24. Rg1 g4 25. Bd4 Rg6 26. fxg4 hxg4 27. Bxg4 Bxg4 28. Rxg4 Rxg4 29. Qxg4+ Kf7 30. Qe6# 1/2-1/2",
                "days_ago": 2,
            },
            {
                "white": "Grandmaster_Steve",
                "black": "Stockfish_Level8 (3000)",
                "result": "0-1",
                "platform": "Engine Challenge",
                "opening": "Caro-Kann: Advance Variation",
                "pgn": "1. e4 c6 2. d4 d5 3. e5 Bf5 4. h4 h5 5. Bd3 Bxd3 6. Qxd3 e6 7. Bg5 Qb6 8. Nd2 c5 9. c4 Qxb2 10. Rd1 Qxd4 11. Qb3 Qxe5+ 12. Ne2 Qc7 13. cxd5 exd5 14. O-O Nf6 15. Nf4 Be7 16. Bxf6 Bxf6 17. Nxd5 Qc6 18. Ne4 Nd7 19. Nexf6+ gxf6 20. Rfe1+ Kf8 21. Ne7 Qc7 22. Nf5 Ne5 23. f4 c4 24. Qb4+ Kg8 25. fxe5 fxe5 26. Rd6 0-1",
                "days_ago": 3,
            },
            {
                "white": "Fabiano_Engine (2800)",
                "black": "Grandmaster_Steve",
                "result": "1-0",
                "platform": "Classical Invitational",
                "opening": "Ruy Lopez: Berlin Defense",
                "pgn": "1. e4 e5 2. Nf3 Nc6 3. Bb5 Nf6 4. O-O Nxe4 5. d4 Nd6 6. Bxc6 dxc6 7. dxe5 Nf5 8. Qxd8+ Kxd8 9. h3 Ke8 10. Nc3 h5 11. Bf4 Be7 12. Rad1 Be6 13. Ng5 Rh6 14. g3 Rd8 15. Rxd8+ Bxd8 16. Rd1 Be7 17. Kg2 Bc8 18. Nce4 b6 19. e6 fxe6 20. Bxc7 c5 21. c3 Bb7 22. Kg1 Rg6 23. h4 Bd5 24. b3 c4 25. b4 Kd7 26. Bf4 Kc6 27. a4 a6 28. Kf1 b5 29. a5 1-0",
                "days_ago": 4,
            },
            {
                "white": "Grandmaster_Steve",
                "black": "Ding_Positional (2780)",
                "result": "1-0",
                "platform": "World Rapid",
                "opening": "English Opening: Anglo-Indian",
                "pgn": "1. c4 Nf6 2. Nc3 e6 3. e4 d5 4. e5 d4 5. exf6 dxc3 6. bxc3 Qxf6 7. d4 c5 8. Nf3 h6 9. Bd3 cxd4 10. cxd4 Bb4+ 11. Bd2 Bxd2+ 12. Qxd2 O-O 13. O-O Nc6 14. Qe3 Rd8 15. Rad1 b6 16. Qe4 Bb7 17. d5 exd5 18. Qh7+ Kf8 19. cxd5 Ne7 20. Qh8+ Ng8 21. Bh7 Ke7 22. Bxg8 Kd6 23. Qh7 Rxg8 24. Nd4 1-0",
                "days_ago": 5,
            },
        ],
        "blindspots": [
            {
                "pattern_id": "ENDGAME_OVERPUSH",
                "title": "Over-pressing in equal endgames",
                "description": "Attempting aggressive king breakthroughs in drawish rook endings with neutral activity.",
                "frequency_score": 0.38,
                "suggested_focus": "Endgame Conversion & Prophylaxis",
                "sample_fen": "8/5pk1/1r4p1/4P2p/5P2/6P1/7P/3R2K1 w - - 0 38",
            },
            {
                "pattern_id": "TIME_SCRAMBLE_SICILIAN",
                "title": "Time scrambles in complex Sicilians",
                "description": "Missing quiet defensive retreats when calculating mating combinations under 30 seconds.",
                "frequency_score": 0.29,
                "suggested_focus": "Clock Management & Calm Resourcefulness",
                "sample_fen": "r4rk1/1b1nbppp/pq1pp3/1p4P1/3NPP2/2N1B3/PPP1Q2P/2KR2R1 w - - 0 15",
            },
            {
                "pattern_id": "PREMATURE_OUTPOST_TRADE",
                "title": "Premature piece simplification",
                "description": "Trading dominant minor pieces too early against stubborn deep-calculation engine defenses.",
                "frequency_score": 0.21,
                "suggested_focus": "Positional Bind & Tension Maintenance",
                "sample_fen": "r2q1rk1/pp1b1ppp/2n1pn2/3p4/2PP4/2NB1N2/PP3PPP/R2Q1RK1 w - - 0 11",
            },
        ],
    },
    "alice@test.com": {
        "username": "Alice_Tactics",
        "password": "SuperSecretPassword123!",
        "rating": 1640,
        "archetype": "Tactical",
        "games": [
            {
                "white": "Alice_Tactics",
                "black": "TacticalWizard (1620)",
                "result": "1-0",
                "platform": "Rapid Arena",
                "opening": "Italian Game: Evans Gambit",
                "pgn": "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. b4 Bxb4 5. c3 Ba5 6. d4 exd4 7. O-O Nge7 8. Ng5 d5 9. exd5 Ne5 10. Bb3 O-O 11. cxd4 N5g6 12. Qh5 h6 13. Nxf7 Rxf7 14. d6 Qxd6 15. Qxa5 Be6 16. Ba3 Qd7 17. Bxe6 Qxe6 18. Qxc7 Nd5 19. Qg3 Ngf4 20. Kh1 Ne2 21. Qd3 Ndf4 22. Qe3 Qg4 23. Qf3 Qxf3 24. gxf3 Nxd4 25. Nd2 Nc2 26. Bb2 Nxa1 27. Bxa1 Rd8 28. Ne4 1-0",
                "days_ago": 1,
            },
            {
                "white": "Bob_Positional (1780)",
                "black": "Alice_Tactics",
                "result": "1-0",
                "platform": "Club Match",
                "opening": "French Defense: Winawer",
                "pgn": "1. e4 e6 2. d4 d5 3. Nc3 Bb4 4. e5 c5 5. a3 Bxc3+ 6. bxc3 Ne7 7. Qg4 Qc7 8. Qxg7 Rg8 9. Qxh7 cxd4 10. Ne2 Nbc6 11. f4 Bd7 12. Qd3 dxc3 13. Nxc3 a6 14. Rb1 Na5 15. h4 Nf5 16. Rh3 Nc4 17. h5 O-O-O 18. h6 Rg6 19. h7 Rh8 20. Rb4 Qc5 21. Ne2 Bb5 22. Qc3 Rg7 23. a4 Bc6 24. Rb1 Rgxh7 25. Rxh7 Rxh7 26. g4 Nfe3 27. Qd3 Rh1 28. Bxe3 Nxe3 29. Kd2 Nxf1+ 30. Rxf1 Rxf1 1-0",
                "days_ago": 2,
            },
            {
                "white": "Alice_Tactics",
                "black": "PuzzleBot_Medium (1600)",
                "result": "1-0",
                "platform": "Sparring Practice",
                "opening": "Scotch Game: Classical",
                "pgn": "1. e4 e5 2. Nf3 Nc6 3. d4 exd4 4. Nxd4 Bc5 5. Be3 Qf6 6. c3 Nge7 7. Bc4 Ne5 8. Be2 Qg6 9. O-O d6 10. f3 O-O 11. Nd2 Bb6 12. Kh1 f5 13. f4 Ng4 14. Bg1 fxe4 15. f5 Bxf5 16. Nxf5 Nxf5 17. Bxg4 Bxg1 18. Bxf5 Rxf5 19. Kxg1 e3 20. Nf3 Raf8 21. Qe2 Qh6 22. Rae1 Re8 23. Qd3 Qf4 24. Re2 c5 25. b3 d5 26. Rfe1 d4 27. cxd4 cxd4 28. Qxd4 1-0",
                "days_ago": 3,
            },
            {
                "white": "RapidRival (1680)",
                "black": "Alice_Tactics",
                "result": "1-0",
                "platform": "Lichess Rated",
                "opening": "Sicilian Defense: Dragon",
                "pgn": "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 g6 6. Be3 Bg7 7. f3 O-O 8. Qd2 Nc6 9. Bc4 Bd7 10. O-O-O Rc8 11. Bb3 Ne5 12. h4 h5 13. Bg5 Rc5 14. Kb1 b5 15. g4 hxg4 16. f4 Nc4 17. Qe2 Nh5 18. f5 Ng3 19. Qxg4 Nxh1 20. Rxh1 Bxd4 21. Nd5 Re8 22. h5 gxf5 23. exf5 Kh8 24. Qxd4+ f6 25. Nxf6 exf6 26. Bxf6+ Kh7 27. Bxd8 Rxd8 28. Rg1 Rg8 29. Rxg8 Kxg8 30. Ba4 1-0",
                "days_ago": 4,
            },
            {
                "white": "Alice_Tactics",
                "black": "ClubKnight (1590)",
                "result": "1-0",
                "platform": "Tournament Swiss",
                "opening": "Scandinavian: Mieses-Kotroc",
                "pgn": "1. e4 d5 2. exd5 Qxd5 3. Nc3 Qa5 4. d4 Nf6 5. Nf3 c6 6. Bc4 Bf5 7. Bd2 e6 8. Nd5 Qd8 9. Nxf6+ gxf6 10. Bb3 Nd7 11. Qe2 Qc7 12. Nh4 Bg6 13. O-O-O O-O-O 14. g3 Bd6 15. f4 Rhe8 16. Rhe1 Nb6 17. f5 exf5 18. Qxe8 Rxe8 19. Rxe8+ Kd7 20. Rde1 Nd5 21. c4 f4 22. c5 fxg3 23. cxd6 Qxd6 24. Bxd5 Qxd5 25. R1e7+ Kd6 26. Bf4+ 1-0",
                "days_ago": 6,
            },
        ],
        "blindspots": [
            {
                "pattern_id": "KNIGHT_FORK_BLINDNESS",
                "title": "Knight fork opportunities & vulnerabilities",
                "description": "Overlooking short-range knight jumps that fork your king and major pieces during active pawn pushes.",
                "frequency_score": 0.68,
                "suggested_focus": "Knight Geography & Multi-target Geometry",
                "sample_fen": "r1b1k2r/pp3ppp/2n1p3/3pP3/3N1P2/2N5/PPP3PP/R2QKB1R b KQkq - 0 9",
            },
            {
                "pattern_id": "KING_SAFETY_PREMATURE_ATTACK",
                "title": "Neglecting king safety before attacking",
                "description": "Launching wing attacks and piece sacrifices while your own king sits exposed on an uncastled e-file.",
                "frequency_score": 0.54,
                "suggested_focus": "Castling Priority & Central Control",
                "sample_fen": "r1bqk2r/pp3ppp/2n1pn2/2ppP3/3P4/2PB1N2/P1P2PPP/R1BQK2R w KQkq - 0 8",
            },
            {
                "pattern_id": "GREEDY_PAWN_CAPTURE",
                "title": "Poisoned central pawn captures",
                "description": "Snatching side pawns that open diagonals directly pointing at your king and unprotected rooks.",
                "frequency_score": 0.41,
                "suggested_focus": "Tactical Traps & Prophylactic Checks",
                "sample_fen": "rnbqkb1r/pp2pppp/5n2/2p5/3PP3/2N5/PPP3PP/R1BQKBNR w KQkq - 0 5",
            },
        ],
    },
    "bob@test.com": {
        "username": "Bob_Positional",
        "password": "SuperSecretPassword456!",
        "rating": 1780,
        "archetype": "Positional",
        "games": [
            {
                "white": "Bob_Positional",
                "black": "Alice_Tactics (1640)",
                "result": "1-0",
                "platform": "Club Match",
                "opening": "French Defense: Winawer",
                "pgn": "1. e4 e6 2. d4 d5 3. Nc3 Bb4 4. e5 c5 5. a3 Bxc3+ 6. bxc3 Ne7 7. Qg4 Qc7 8. Qxg7 Rg8 9. Qxh7 cxd4 10. Ne2 Nbc6 11. f4 Bd7 12. Qd3 dxc3 13. Nxc3 a6 14. Rb1 Na5 15. h4 Nf5 16. Rh3 Nc4 17. h5 O-O-O 18. h6 Rg6 19. h7 Rh8 20. Rb4 Qc5 21. Ne2 Bb5 22. Qc3 Rg7 23. a4 Bc6 24. Rb1 Rgxh7 25. Rxh7 Rxh7 26. g4 Nfe3 27. Qd3 Rh1 28. Bxe3 Nxe3 29. Kd2 Nxf1+ 30. Rxf1 Rxf1 1-0",
                "days_ago": 2,
            },
            {
                "white": "PawnGrinder (1750)",
                "black": "Bob_Positional",
                "result": "1/2-1/2",
                "platform": "Correspondence Classical",
                "opening": "Queen's Gambit Declined: Tartakower",
                "pgn": "1. d4 d5 2. c4 e6 3. Nc3 Nf6 4. Bg5 Be7 5. e3 h6 6. Bh4 O-O 7. Nf3 b6 8. cxd5 Nxd5 9. Bxe7 Qxe7 10. Nxd5 exd5 11. Rc1 Be6 12. Qa4 c5 13. Qa3 Rc8 14. Be2 a5 15. O-O Nd7 16. Bb5 Nf6 17. Ne5 Qd6 18. Rc2 Ne4 19. Rfc1 c4 20. Qxd6 Nxd6 21. Bc6 Ra7 22. a4 f6 23. Ng6 Kf7 24. Nf4 Rxc6 25. b3 Rac7 26. bxc4 Rxc4 27. Rxc4 Rxc4 28. Rxc4 dxc4 29. Nxe6 Kxe6 1/2-1/2",
                "days_ago": 3,
            },
            {
                "white": "Bob_Positional",
                "black": "PositionalMaster (1810)",
                "result": "0-1",
                "platform": "Weekend Open",
                "opening": "Slav Defense: Chebanenko",
                "pgn": "1. d4 d5 2. c4 c6 3. Nf3 Nf6 4. Nc3 a6 5. e3 b5 6. b3 Bg4 7. Be2 e6 8. O-O Nbd7 9. Bb2 Bd6 10. h3 Bh5 11. Rc1 O-O 12. Ne5 Bxe2 13. Nxe2 Rc8 14. Nf4 Qe7 15. Nfd3 Ne4 16. cxd5 cxd5 17. Qe2 Nxe5 18. dxe5 Ba3 19. Bxa3 Qxa3 20. Qb2 Qxb2 21. Nxb2 Nc3 22. Kh2 Nxa2 23. Ra1 Nb4 24. Rfc1 g5 25. Kg3 Kg7 26. Kg4 Kg6 27. f4 h5+ 28. Kf3 Kf5 29. g4+ hxg4+ 30. hxg4+ Kg6 31. Ke2 Rh8 32. Rxc8 Rxc8 33. Nd3 Rc2+ 0-1",
                "days_ago": 4,
            },
            {
                "white": "Bob_Positional",
                "black": "Stockfish_Level5 (1700)",
                "result": "1-0",
                "platform": "Practice Engine",
                "opening": "London System: Main Line",
                "pgn": "1. d4 d5 2. Bf4 Nf6 3. e3 c5 4. c3 Nc6 5. Nd2 Bf5 6. Ngf3 e6 7. Nh4 Bg4 8. Qb3 Qb6 9. h3 Bh5 10. g4 Bg6 11. Nxg6 hxg6 12. Be2 Be7 13. g5 Nd7 14. h4 c4 15. Qc2 e5 16. dxe5 Ndxe5 17. O-O-O O-O-O 18. Nf3 f6 19. gxf6 gxf6 20. Nxe5 Nxe5 21. Bxe5 fxe5 22. h5 gxh5 23. Rxh5 Rxh5 24. Bxh5 Kb8 25. Qf5 Qf6 26. Bg4 d4 27. Qxf6 Bxf6 28. cxd4 exd4 29. exd4 Bxd4 30. Kc2 Kc7 31. f3 b5 32. b3 1-0",
                "days_ago": 5,
            },
            {
                "white": "EndgameExpert (1820)",
                "black": "Bob_Positional",
                "result": "1/2-1/2",
                "platform": "Rapid League",
                "opening": "Nimzo-Indian: Rubinstein",
                "pgn": "1. d4 Nf6 2. c4 e6 3. Nc3 Bb4 4. e3 O-O 5. Bd3 d5 6. Nf3 c5 7. O-O Nc6 8. a3 Bxc3 9. bxc3 Qc7 10. cxd5 exd5 11. a4 Re8 12. Ba3 c4 13. Bc2 Bg4 14. h3 Bh5 15. Qb1 Bxf3 16. gxf3 Qd7 17. Kg2 g6 18. Rh1 Nh5 19. Qg1 f5 20. f4 Nf6 21. Kf3 Ne4 22. Bxe4 fxe4+ 23. Ke2 Kh8 24. Qg4 Qf7 25. h4 Qf5 26. Rag1 Qxg4+ 27. Rxg4 Re6 28. h5 gxh5 29. Rxh5 Rd8 30. Rhg5 a6 31. Bc5 b5 32. axb5 axb5 33. f5 Rf6 34. Rh4 Ra8 1/2-1/2",
                "days_ago": 7,
            },
        ],
        "blindspots": [
            {
                "pattern_id": "PASSIVE_BISHOP_RETREAT",
                "title": "Passive bishop retreats into locked chains",
                "description": "Burying your light-squared bishop behind your own pawn structure instead of seeking outside active outposts.",
                "frequency_score": 0.72,
                "suggested_focus": "Piece Activity & Diagonal Freedom",
                "sample_fen": "r1bq1rk1/pp1nbppp/2p1pn2/3p4/2PP4/2N1PN2/PPB2PPP/R1BQK2R w KQ - 0 8",
            },
            {
                "pattern_id": "ENDGAME_SIMPLIFICATION_HESITATION",
                "title": "Hesitation in winning simplified endgames",
                "description": "Failing to transition cleanly into winning pawn-up rook endings out of fear of counter-play.",
                "frequency_score": 0.53,
                "suggested_focus": "Lucena Technique & King Aggression",
                "sample_fen": "8/5pk1/4p3/3pP1p1/2rP4/4K1P1/7P/3R4 b - - 0 42",
            },
            {
                "pattern_id": "SLOW_CENTRAL_BREAK_RESPONSE",
                "title": "Delayed reaction to explosive pawn breaks",
                "description": "Playing quiet flank moves while opponent blows open the center with thematic ...c5 and ...e5 breaks.",
                "frequency_score": 0.46,
                "suggested_focus": "Central Tension & Dynamic Defense",
                "sample_fen": "r2q1rk1/1p1nbppp/p1p1pn2/3p4/2PP4/1PN1PN2/PB2BPPP/R2Q1RK1 b - - 0 10",
            },
        ],
    },
    "user@caissaminds.com": {
        "username": "Demo_Player",
        "password": "Password123!",
        "rating": 1420,
        "archetype": "Intuitive",
        "games": [
            {
                "white": "Demo_Player",
                "black": "Mikhail_Tal_AI (1500)",
                "result": "0-1",
                "platform": "Sparring Coach Match",
                "opening": "Vienna Game: Falkbeer",
                "pgn": "1. e4 e5 2. Nc3 Nf6 3. f4 d5 4. fxe5 Nxe4 5. Qf3 f5 6. d3 Nxc3 7. bxc3 d4 8. Qg3 dxc3 9. Be2 Be6 10. Nh3 Nc6 11. O-O Qd7 12. Nf4 Nd4 13. Bh5+ g6 14. Bd1 O-O-O 15. Be3 Bc5 16. Kh1 Rhe8 17. Qf2 Bb6 18. a4 a5 19. Rb1 Qxa4 20. Bf3 Ba2 21. Ra1 Qxc2 22. Rxa2 Qxf2 23. Raxf2 Rxe5 24. Bxd4 Rxd4 25. Ne2 Rxd3 26. Nc1 Rd8 27. Rc2 Bd4 28. g3 b5 29. Ne2 b4 30. Nxd4 Rxd4 31. Ra1 Rc5 0-1",
                "days_ago": 1,
            },
            {
                "white": "CasualPlayer99 (1390)",
                "black": "Demo_Player",
                "result": "0-1",
                "platform": "Online Blitz",
                "opening": "Four Knights Game",
                "pgn": "1. e4 e5 2. Nf3 Nc6 3. Nc3 Nf6 4. Bb5 Bb4 5. O-O O-O 6. d3 d6 7. Bg5 Bxc3 8. bxc3 Qe7 9. Re1 Nd8 10. d4 Ne6 11. Bc1 c5 12. dxe5 dxe5 13. Nxe5 Nc7 14. Nxf7 Nxb5 15. Ng5 h6 16. e5 Ng4 17. Qd5+ Kh8 18. Ne4 Qxe5 19. Qxe5 Nxe5 20. Nxc5 Nc4 21. a4 Nxc3 22. Re7 b6 23. Nd3 Nd5 24. Re4 Nd6 25. Rd4 Bb7 26. Ba3 Rfd8 27. c4 Nf5 0-1",
                "days_ago": 2,
            },
            {
                "white": "Demo_Player",
                "black": "TacticalTrainer (1450)",
                "result": "0-1",
                "platform": "Training Game",
                "opening": "Queen's Gambit: Chigorin",
                "pgn": "1. d4 d5 2. c4 Nc6 3. Nf3 Bg4 4. cxd5 Bxf3 5. gxf3 Qxd5 6. e3 e5 7. Nc3 Bb4 8. Bd2 Bxc3 9. bxc3 Qd6 10. Rb1 b6 11. Bg2 Nge7 12. O-O O-O 13. f4 exf4 14. e4 Rad8 15. Qf3 Ng6 16. e5 Ncxe5 17. dxe5 Qxd2 18. Rbd1 Qxa2 19. Qe4 Qe6 20. Rde1 Rfe8 21. Qb7 Qc4 22. Qxa7 Nxe5 23. Qb7 f3 24. Bxf3 Qxc3 25. Bg2 Rd6 26. Re3 Qc5 27. Rfe1 Rde6 28. Bd5 R6e7 0-1",
                "days_ago": 4,
            },
            {
                "white": "BeginnerBot (1300)",
                "black": "Demo_Player",
                "result": "0-1",
                "platform": "Casual Sparring",
                "opening": "Giuoco Piano: Giuoco Pianissimo",
                "pgn": "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. d3 Nf6 5. Nc3 d6 6. h3 h6 7. O-O a6 8. Be3 Ba7 9. Bxa7 Rxa7 10. d4 O-O 11. Re1 Re8 12. dxe5 dxe5 13. Qxd8 Rxd8 14. Rad1 Re8 15. Nd5 Nxd5 16. exd5 Na5 17. Nxe5 Rxe5 18. Rxe5 Nxc4 19. Re8+ Kh7 20. Rxc8 b5 21. b3 Nd6 22. Rd8 a5 23. Re1 a4 24. b4 a3 25. Re3 Ra4 26. c3 Ra7 27. Kf1 Kg6 28. Ke2 0-1",
                "days_ago": 5,
            },
            {
                "white": "Demo_Player",
                "black": "RapidClub (1410)",
                "result": "1/2-1/2",
                "platform": "Club Rapid",
                "opening": "Petrov Defense: Classical",
                "pgn": "1. e4 e5 2. Nf3 Nf6 3. Nxe5 d6 4. Nf3 Nxe4 5. d4 d5 6. Bd3 Bd6 7. O-O O-O 8. c4 c6 9. Nc3 Nxc3 10. bxc3 dxc4 11. Bxc4 Bg4 12. h3 Bh5 13. Re1 Nd7 14. Bd3 Re8 15. Be3 Nf6 16. Rb1 Qc7 17. Be2 Nd5 18. Bd2 Nf4 19. Bxf4 Bxf4 20. Qb3 b6 21. a4 Re7 22. g4 Bg6 23. Bf1 Bxb1 24. Rxe7 Qxe7 25. Qxb1 Re8 1/2-1/2",
                "days_ago": 7,
            },
        ],
        "blindspots": [
            {
                "pattern_id": "BACK_RANK_WEAKNESS",
                "title": "Back-rank mate vulnerabilities",
                "description": "Failing to play prophylactic luft (h3/g3) before sending rooks into enemy territory on the 7th rank.",
                "frequency_score": 0.65,
                "suggested_focus": "Back-Rank Awareness & Luft Creation",
                "sample_fen": "6k1/5ppp/8/8/8/8/4RPPP/6K1 w - - 0 30",
            },
            {
                "pattern_id": "PIN_EXPLOITATION_EFILE",
                "title": "Pins along the e-file and diagonal skewers",
                "description": "Leaving the king and queen on the same line, resulting in devastating pins by opposing bishops and rooks.",
                "frequency_score": 0.59,
                "suggested_focus": "Alignment Breaking & Pin Recognition",
                "sample_fen": "r3k2r/ppp1qppp/2n1b3/3p4/3P4/2N2N2/PPP1QPPP/R3KB1R w KQkq - 0 9",
            },
            {
                "pattern_id": "HASTY_OUTPOST_GIFT",
                "title": "Hasty pawn pushes creating outpost holes",
                "description": "Pushing pawns to attack without noticing you permanently weaken central squares for enemy knights.",
                "frequency_score": 0.48,
                "suggested_focus": "Pawn Structure Integrity & Square Control",
                "sample_fen": "r1bqkb1r/pp3ppp/2n1pn2/2pp4/3P1B2/2N1PN2/PPP2PPP/R2QKB1R w KQkq - 0 6",
            },
        ],
    },
}


def seed_demo_accounts(db: Session) -> None:
    """Seeds distinct users, games, and blind spots for all 4 demo accounts."""
    now = datetime.now(timezone.utc)

    for email, data in DEMO_ACCOUNTS.items():
        user = db.query(User).filter(User.email == email.lower()).first()
        if not user:
            user = User(
                email=email.lower(),
                username=data["username"],
                hashed_password=hash_password(data["password"]),
                rating=data["rating"],
                archetype=data["archetype"],
                is_active=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            logger.info("CREATED user: %s (id=%d)", user.email, user.id)
        else:
            # Update rating and archetype
            user.rating = data["rating"]
            user.archetype = data["archetype"]
            user.username = data["username"]
            db.commit()

        # Remove previous games for this user to ensure clean distinct seed
        db.query(Game).filter(Game.user_id == user.id).delete()
        db.commit()

        # Add games
        for g_data in data["games"]:
            played_dt = now - timedelta(days=g_data.get("days_ago", 1))
            game = Game(
                user_id=user.id,
                platform=g_data["platform"],
                external_id=g_data.get("opening", "Standard Match"),
                pgn=g_data["pgn"],
                white_player=g_data["white"],
                black_player=g_data["black"],
                result=g_data["result"],
                played_at=played_dt,
                created_at=played_dt,
            )
            db.add(game)
        db.commit()

        # Remove previous blind spots and seed new ones
        db.query(BlindSpotRecord).filter(BlindSpotRecord.user_id == user.id).delete()
        db.commit()

        for b_data in data["blindspots"]:
            spot = BlindSpotRecord(
                user_id=user.id,
                pattern_id=b_data["pattern_id"],
                title=b_data["title"],
                description=b_data["description"],
                frequency_score=b_data["frequency_score"],
                sample_fen=b_data["sample_fen"],
                suggested_focus=b_data["suggested_focus"],
            )
            db.add(spot)
        db.commit()

        logger.info(
            "SEEDED account %s -> %d games, %d blind spots",
            email,
            len(data["games"]),
            len(data["blindspots"]),
        )


if __name__ == "__main__":
    db = SessionLocal()
    try:
        seed_demo_accounts(db)
        print("[+] Successfully seeded all 4 demo accounts with distinct games and blind spots!")
    finally:
        db.close()
