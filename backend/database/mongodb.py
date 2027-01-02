"""
MongoDB connection and index management module.

TECHNICAL: Singleton MongoClient wrapper connecting to document stores for rooms,
chat sessions, and security logs, initializing unique indices at startup.

PLAIN ENGLISH: Manages document database connections for live rooms, chat, and spectator sessions.

Phase: 3 | Sprint: R2 | Author: Cursor
"""

from __future__ import annotations

import os
from dotenv import load_dotenv
from pymongo import ASCENDING, MongoClient
from pymongo.database import Database

load_dotenv()

_mongo_client: MongoClient | None = None


def get_mongodb_url() -> str:
    return os.getenv("MONGODB_URL") or "mongodb://localhost:27017"


def get_mongo_client() -> MongoClient:
    """
    TECHNICAL: Returns a singleton MongoClient instance.
    PLAIN ENGLISH: Reuses one MongoDB connection across the application.
    """
    global _mongo_client
    if _mongo_client is None:
        _mongo_client = MongoClient(get_mongodb_url())
    return _mongo_client


def get_mongo_db() -> Database:
    """
    TECHNICAL: Returns handle to the configured MongoDB database.
    PLAIN ENGLISH: Gets the CaissaMinds database from MongoDB.
    """
    db_name = os.getenv("MONGODB_DB_NAME", "caissaminds")
    return get_mongo_client()[db_name]


def init_mongo_indexes() -> None:
    """
    TECHNICAL: Builds indexes on rooms, chat_sessions, and telegram_sessions collections.
               Supports MongoDB Atlas (mongodb+srv://) and local instances.
    PLAIN ENGLISH: Connects to MongoDB (local or Atlas cloud) and prepares room/chat collections.
    """
    import logging
    _log = logging.getLogger("caissaminds.mongodb")
    url = get_mongodb_url()
    db_name = os.getenv("MONGODB_DB_NAME", "caissaminds")
    client: MongoClient | None = None
    try:
        timeout_ms = 4000 if "mongodb+srv" in url else 800
        client = MongoClient(url, serverSelectionTimeoutMS=timeout_ms)
        client.admin.command("ping")
        db = client[db_name]
        db.rooms.create_index([("roomId", ASCENDING)], unique=True, name="idx_rooms_room_id")
        db.rooms.create_index([("hostId", ASCENDING)], name="idx_rooms_host_user_id")
        db.chat_sessions.create_index([("room_id", ASCENDING)], name="idx_chat_sessions_room_id")
        db.telegram_sessions.create_index([("user_id", ASCENDING)], name="idx_telegram_sessions_user_id")
        _log.info("MONGODB_CONNECTED: Successfully connected to MongoDB (%s)", "Atlas" if "mongodb+srv" in url else "Local")
    except Exception as exc:
        _log.info("MongoDB offline or unreachable (%s) — running in standalone local mode", exc)
    finally:
        if client is not None:
            client.close()
