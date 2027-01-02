"""
TECHNICAL: Persistent storage for banned IP addresses using SQLite.
           Supports add, remove, check, and list operations.
           Data persists across restarts via SECURITY_DB_PATH.
           ISL coverage: Topic 3 (Banned IP management).
PLAIN ENGLISH: A database of IP addresses that are not allowed
               to connect. Admins can add or remove IPs.
Phase: 9 | Sprint: 9-1
"""
import os
import sqlite3
import logging
from contextlib import closing
from datetime import datetime, timezone

logger = logging.getLogger("caissaminds.security.banned_ips")

SECURITY_DB_PATH = os.getenv(
    "SECURITY_DB_PATH",
    "./data/security_events.sqlite"
)


class BannedIPStore:
    """
    TECHNICAL: SQLite-backed persistent IP blocklist with
               reason tracking and timestamp.
    PLAIN ENGLISH: Keeps a permanent list of blocked IP addresses
                   that survives server restarts.
    """

    def __init__(self, db_path: str = ""):
        """
        TECHNICAL: Initialises SQLite connection and creates table.
        PLAIN ENGLISH: Sets up the banned IP database.
        """
        self.db_path = db_path or SECURITY_DB_PATH
        parent = os.path.dirname(self.db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        """
        TECHNICAL: Creates banned_ips table if not exists.
        PLAIN ENGLISH: Creates the database table for banned IPs.
        """
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS banned_ips (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ip_address TEXT UNIQUE NOT NULL,
                    reason TEXT DEFAULT '',
                    banned_at TEXT NOT NULL,
                    banned_by TEXT DEFAULT 'system'
                )
            """)
            conn.commit()

    def ban_ip(
        self,
        ip_address: str,
        reason: str = "",
        banned_by: str = "system"
    ) -> bool:
        """
        TECHNICAL: Inserts IP into banned_ips table. Returns False
                   if already banned (UNIQUE constraint).
        PLAIN ENGLISH: Adds an IP address to the ban list.
        """
        try:
            with closing(sqlite3.connect(self.db_path)) as conn:
                conn.execute(
                    """INSERT INTO banned_ips
                       (ip_address, reason, banned_at, banned_by)
                       VALUES (?, ?, ?, ?)""",
                    (ip_address, reason,
                     datetime.now(timezone.utc).isoformat(), banned_by)
                )
                conn.commit()
            try:
                from backend.database.redis_client import ip_ban_cache_add
                ip_ban_cache_add(ip_address)
            except Exception:
                pass
            return True
        except sqlite3.IntegrityError:
            return False

    def unban_ip(self, ip_address: str) -> bool:
        """
        TECHNICAL: Removes IP from banned_ips table.
        PLAIN ENGLISH: Removes an IP address from the ban list.
        """
        with closing(sqlite3.connect(self.db_path)) as conn:
            cursor = conn.execute(
                "DELETE FROM banned_ips WHERE ip_address = ?",
                (ip_address,)
            )
            conn.commit()
            removed = cursor.rowcount > 0
        if removed:
            try:
                from backend.database.redis_client import ip_ban_cache_remove
                ip_ban_cache_remove(ip_address)
            except Exception:
                pass
        return removed

    def is_banned(self, ip_address: str) -> bool:
        """
        TECHNICAL: Checks if IP exists in banned_ips table.
        PLAIN ENGLISH: Checks if an IP is currently banned.
        """
        with closing(sqlite3.connect(self.db_path)) as conn:
            row = conn.execute(
                "SELECT 1 FROM banned_ips WHERE ip_address = ?",
                (ip_address,)
            ).fetchone()
        return row is not None

    def list_banned(self) -> list[dict]:
        """
        TECHNICAL: Returns all banned IPs with metadata.
        PLAIN ENGLISH: Returns the full ban list.
        """
        with closing(sqlite3.connect(self.db_path)) as conn:
            rows = conn.execute(
                "SELECT ip_address, reason, banned_at, banned_by "
                "FROM banned_ips ORDER BY banned_at DESC"
            ).fetchall()
        return [
            {
                "ip_address": r[0], "reason": r[1],
                "banned_at": r[2], "banned_by": r[3]
            }
            for r in rows
        ]

    def count(self) -> int:
        """
        TECHNICAL: Returns total count of banned IPs.
        PLAIN ENGLISH: Returns how many IPs are banned.
        Phase: 9 | Sprint: 9-1
        """
        with closing(sqlite3.connect(self.db_path)) as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM banned_ips"
            ).fetchone()[0]
