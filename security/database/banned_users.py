"""
TECHNICAL: Persistent storage for banned user accounts using SQLite.
           Supports add, remove, check, and list operations.
           Tracks username, reason, and ban timestamp.
           ISL coverage: Topic 3 (Banned User management).
PLAIN ENGLISH: A database of user accounts that are permanently
               banned from the platform. Admins can add or remove.
Phase: 9 | Sprint: 9-1
"""
import os
import sqlite3
import logging
from datetime import datetime, timezone

logger = logging.getLogger("caissaminds.security.banned_users")

SECURITY_DB_PATH = os.getenv(
    "SECURITY_DB_PATH",
    "./data/security_events.sqlite"
)


class BannedUserStore:
    """
    TECHNICAL: SQLite-backed persistent user blocklist with
               reason tracking and timestamp.
    PLAIN ENGLISH: Keeps a permanent list of banned usernames
                   that survives server restarts.
    """

    def __init__(self, db_path: str = ""):
        """
        TECHNICAL: Initialises SQLite connection and creates table.
        PLAIN ENGLISH: Sets up the banned users database.
        Phase: 9 | Sprint: 9-1
        """
        self.db_path = db_path or SECURITY_DB_PATH
        parent = os.path.dirname(self.db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        """
        TECHNICAL: Creates banned_users table if not exists.
        PLAIN ENGLISH: Creates the database table for banned users.
        Phase: 9 | Sprint: 9-1
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS banned_users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    reason TEXT DEFAULT '',
                    banned_at TEXT NOT NULL,
                    banned_by TEXT DEFAULT 'system'
                )
            """)
            conn.commit()

    def ban_user(
        self,
        username: str,
        reason: str = "",
        banned_by: str = "system"
    ) -> bool:
        """
        TECHNICAL: Inserts username into banned_users table.
                   Returns False if already banned.
        PLAIN ENGLISH: Adds a username to the ban list.
        Phase: 9 | Sprint: 9-1
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    """INSERT INTO banned_users
                       (username, reason, banned_at, banned_by)
                       VALUES (?, ?, ?, ?)""",
                    (username, reason,
                     datetime.now(timezone.utc).isoformat(), banned_by)
                )
                conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def unban_user(self, username: str) -> bool:
        """
        TECHNICAL: Removes username from banned_users table.
        PLAIN ENGLISH: Removes a user from the ban list.
        Phase: 9 | Sprint: 9-1
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "DELETE FROM banned_users WHERE username = ?",
                (username,)
            )
            conn.commit()
            return cursor.rowcount > 0

    def is_banned(self, username: str) -> bool:
        """
        TECHNICAL: Checks if username exists in banned_users table.
        PLAIN ENGLISH: Checks if a user is currently banned.
        Phase: 9 | Sprint: 9-1
        """
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT 1 FROM banned_users WHERE username = ?",
                (username,)
            ).fetchone()
        return row is not None

    def list_banned(self) -> list[dict]:
        """
        TECHNICAL: Returns all banned users with metadata.
        PLAIN ENGLISH: Returns the full user ban list.
        Phase: 9 | Sprint: 9-1
        """
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT username, reason, banned_at, banned_by "
                "FROM banned_users ORDER BY banned_at DESC"
            ).fetchall()
        return [
            {
                "username": r[0], "reason": r[1],
                "banned_at": r[2], "banned_by": r[3]
            }
            for r in rows
        ]

    def count(self) -> int:
        """
        TECHNICAL: Returns total count of banned users.
        PLAIN ENGLISH: Returns how many users are banned.
        Phase: 9 | Sprint: 9-1
        """
        with sqlite3.connect(self.db_path) as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM banned_users"
            ).fetchone()[0]
