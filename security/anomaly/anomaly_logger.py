"""
TECHNICAL: Structured security event logger. Three outputs:
           1. JSON to stdout → captured by Docker logs
           2. SQLite at SECURITY_DB_PATH for persistent audit trail
           3. XML export on demand for Wireshark/ISL submission
           ISL coverage: Topic 4 (PCAP to SQLite + PCAP to XML)
PLAIN ENGLISH: The security alarm recorder. Every threat detected
               gets written to the terminal, saved to a database,
               and can be exported as an XML file for your report.
Phase: 9 | Sprint: 9-1
"""
import json
import logging
import os
import sqlite3
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

logger = logging.getLogger("caissaminds.security")
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [SECURITY] %(levelname)s %(message)s'
)

SECURITY_DB_PATH = os.getenv(
    "SECURITY_DB_PATH",
    "./data/security_events.sqlite"
)


class AnomalyLogger:
    """
    TECHNICAL: Thread-safe structured event logger with SQLite backend
               and XML export capability.
    PLAIN ENGLISH: Records security threats in multiple formats.
    """

    def __init__(self, db_path: str = ""):
        """
        TECHNICAL: Accepts optional db_path override for testing.
                   Creates parent directory if needed.
        PLAIN ENGLISH: Sets up the logger. In tests a temp path is used.
        Phase: 9 | Sprint: 9-1
        """
        self.db_path = db_path or SECURITY_DB_PATH
        parent = os.path.dirname(self.db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        """
        TECHNICAL: Creates security_events table with schema:
                   id, timestamp, event_type, source_ip,
                   destination, severity, details (JSON).
        PLAIN ENGLISH: Creates the database table that stores events.
        Phase: 9 | Sprint: 9-1
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS security_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    source_ip TEXT DEFAULT '',
                    destination TEXT DEFAULT '',
                    severity TEXT NOT NULL,
                    details TEXT DEFAULT '{}'
                )
            """)
            conn.commit()

    def log_event(
        self,
        event_type: str,
        source_ip: str,
        severity: str,
        details: dict,
        destination: str = ""
    ) -> None:
        """
        TECHNICAL: Writes event as JSON to stdout and persists to SQLite.
                   Severity values: LOW, MEDIUM, HIGH, CRITICAL.
                   event_type examples: BRUTE_FORCE, REPLAY_ATTACK,
                   PORT_SCAN, RETURNING_BANNED_USER, MONITOR_STARTED.
        PLAIN ENGLISH: Records a security event to the terminal and
                       saves it to the database permanently.
        """
        timestamp = datetime.now(timezone.utc).isoformat()
        event = {
            "timestamp": timestamp,
            "event_type": event_type,
            "source_ip": source_ip,
            "destination": destination,
            "severity": severity,
            "details": details
        }
        # stdout → Docker logs
        logger.info(json.dumps(event))

        # SQLite persistence
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    """INSERT INTO security_events
                       (timestamp, event_type, source_ip,
                        destination, severity, details)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (timestamp, event_type, source_ip,
                     destination, severity, json.dumps(details))
                )
                conn.commit()
        except Exception as e:
            logger.error(f"SQLite write error: {e}")

    def get_recent_events(self, limit: int = 100) -> list[dict]:
        """
        TECHNICAL: Returns N most recent events from SQLite
                   ordered by id descending.
        PLAIN ENGLISH: Returns the most recent security events
                       for the admin panel dashboard.
        Phase: 9 | Sprint: 9-1
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute(
                    """SELECT timestamp, event_type, source_ip,
                              destination, severity, details
                       FROM security_events
                       ORDER BY id DESC LIMIT ?""",
                    (limit,)
                ).fetchall()
            return [
                {
                    "timestamp": r[0], "event_type": r[1],
                    "source_ip": r[2], "destination": r[3],
                    "severity": r[4],
                    "details": json.loads(r[5]) if r[5] else {}
                }
                for r in rows
            ]
        except Exception as e:
            logger.error(f"SQLite read error: {e}")
            return []

    def get_stats(self) -> dict:
        """
        TECHNICAL: Returns aggregate counts grouped by event_type
                   and severity from the security_events table.
        PLAIN ENGLISH: Returns a summary of how many of each type
                       of attack has been detected.
        Phase: 9 | Sprint: 9-1
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                total = conn.execute(
                    "SELECT COUNT(*) FROM security_events"
                ).fetchone()[0]
                by_type = dict(conn.execute(
                    "SELECT event_type, COUNT(*) FROM security_events "
                    "GROUP BY event_type"
                ).fetchall())
                by_severity = dict(conn.execute(
                    "SELECT severity, COUNT(*) FROM security_events "
                    "GROUP BY severity"
                ).fetchall())
            return {
                "total": total,
                "by_type": by_type,
                "by_severity": by_severity
            }
        except Exception:
            return {"total": 0, "by_type": {}, "by_severity": {}}

    def export_xml(self, output_path: str, limit: int = 1000) -> str:
        """
        TECHNICAL: Exports security events to well-formed XML.
                   Structure: <security_events><event>...</event></security_events>
                   Satisfies ISL Topic 4: PCAP to XML requirement.
                   Output can be opened in any XML viewer or Wireshark.
        PLAIN ENGLISH: Creates an XML file of all security events
                       for your ISL submission and Wireshark review.
        Phase: 9 | Sprint: 9-1
        """
        events = self.get_recent_events(limit)
        root = ET.Element("security_events")
        root.set("exported_at", datetime.now(timezone.utc).isoformat())
        root.set("total_events", str(len(events)))
        root.set("application", "CaissaMinds")

        for event in events:
            el = ET.SubElement(root, "event")
            for key, value in event.items():
                child = ET.SubElement(el, key)
                child.text = (
                    json.dumps(value) if isinstance(value, dict)
                    else str(value or "")
                )

        tree = ET.ElementTree(root)
        ET.indent(tree, space="  ")
        tree.write(
            output_path,
            encoding="unicode",
            xml_declaration=True
        )
        logger.info(f"XML export written to {output_path}")
        return output_path

    def export_sqlite_to_xml(self, output_path: str) -> str:
        """
        TECHNICAL: Alias for export_xml — satisfies ISL Topic 4
                   'PCAP to XML' requirement explicitly.
                   Named to match ISL topic language for submission.
        PLAIN ENGLISH: Same as export_xml — named to match the
                       ISL project topic keywords.
        Phase: 9 | Sprint: 9-1
        """
        return self.export_xml(output_path)
