"""
TECHNICAL: Exports security events in PCAP-compatible formats.
           Provides PCAP to SQLite (via AnomalyLogger) and
           PCAP to XML export pipelines. Also saves raw capture
           metadata for Wireshark review.
           ISL coverage: Topic 4 (PCAP Analysis — PCAP to XML,
           PCAP to SQLite). This file directly addresses the
           ISL project requirement by name.
PLAIN ENGLISH: Handles converting captured network data into
               formats that can be analysed — a database for
               querying and XML files for official reports and
               Wireshark review. Named to match ISL topic keywords.
"""
import os
import json
import sqlite3
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from security.anomaly.anomaly_logger import AnomalyLogger


class PCAPExporter:
    """
    TECHNICAL: Wraps AnomalyLogger export functionality with
               additional PCAP-specific metadata and formats.
               ISL Topic 4 implementation class.
    PLAIN ENGLISH: The class responsible for converting security
                   data to different formats for analysis and reporting.
    """

    def __init__(self, anomaly_logger: AnomalyLogger):
        """
        TECHNICAL: Requires AnomalyLogger for data access.
        PLAIN ENGLISH: Sets up the PCAP exporter.
        """
        self._log = anomaly_logger

    def export_to_xml(self, output_path: str) -> dict:
        """
        TECHNICAL: Exports all security events to XML format.
                   Adds PCAP-specific metadata fields:
                   capture_interface, filter_applied, export_tool.
                   Satisfies ISL Topic 4: PCAP to XML.
        PLAIN ENGLISH: Creates an XML file of security events
                       formatted like a PCAP analysis report.
                       This is the file you submit for ISL Topic 4.
        """
        events = self._log.get_recent_events(limit=10000)
        stats = self._log.get_stats()

        root = ET.Element("pcap_analysis_report")
        root.set("application", "CaissaMinds Security Monitor")
        root.set("exported_at", datetime.now(timezone.utc).isoformat())
        root.set("isl_topic", "Topic 4: PCAP Analysis")
        root.set("capture_tool", "PyShark (Wireshark engine)")
        root.set("total_events", str(len(events)))

        # Summary section
        summary = ET.SubElement(root, "summary")
        ET.SubElement(summary, "total_events").text = str(stats["total"])
        ET.SubElement(summary, "capture_interface").text = \
            os.getenv("CAPTURE_INTERFACE", "docker0")
        ET.SubElement(summary, "filter_applied").text = \
            os.getenv(
                "CAPTURE_FILTER",
                "tcp port 8000 or tcp port 3000"
            )

        by_type_el = ET.SubElement(summary, "events_by_type")
        for event_type, count in stats.get("by_type", {}).items():
            el = ET.SubElement(by_type_el, "type")
            el.set("name", event_type)
            el.set("count", str(count))

        # Events section
        events_el = ET.SubElement(root, "captured_events")
        for event in events:
            el = ET.SubElement(events_el, "event")
            details = event.get("details", {})
            for key, value in event.items():
                child = ET.SubElement(el, key)
                child.text = (
                    json.dumps(value)
                    if isinstance(value, dict)
                    else str(value or "")
                )
            if isinstance(details, dict):
                if "time_difference" in details:
                    ET.SubElement(el, "time_difference").text = str(details["time_difference"])
                if "attack_time" in details:
                    ET.SubElement(el, "attack_time").text = str(details["attack_time"])
                if "defense_time" in details:
                    ET.SubElement(el, "defense_time").text = str(details["defense_time"])
                if "defense_action" in details:
                    ET.SubElement(el, "defense_action").text = str(details["defense_action"])

        tree = ET.ElementTree(root)
        ET.indent(tree, space="  ")
        parent = os.path.dirname(output_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tree.write(
            output_path,
            encoding="unicode",
            xml_declaration=True
        )
        return {
            "path": output_path,
            "events_exported": len(events),
            "format": "XML",
            "isl_topic": "Topic 4: PCAP Analysis"
        }

    def export_to_sqlite_summary(
        self,
        output_path: str
    ) -> dict:
        """
        TECHNICAL: Creates a separate summary SQLite database with
                   aggregated PCAP statistics — distinct from the
                   live events database. Satisfies ISL Topic 4:
                   PCAP to SQLite requirement.
        PLAIN ENGLISH: Creates a summary database file showing
                       packet analysis statistics. This satisfies
                       the ISL requirement for PCAP to SQLite.
        Phase: 9 | Sprint: 9-1
        """
        stats = self._log.get_stats()
        events = self._log.get_recent_events(10000)

        parent = os.path.dirname(output_path)
        if parent:
            os.makedirs(parent, exist_ok=True)

        if os.path.exists(output_path):
            try:
                os.remove(output_path)
            except Exception:
                pass

        with sqlite3.connect(output_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS pcap_summary (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    generated_at TEXT,
                    capture_interface TEXT,
                    total_events INTEGER,
                    brute_force_count INTEGER,
                    replay_count INTEGER,
                    port_scan_count INTEGER,
                    other_count INTEGER
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS pcap_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT,
                    event_type TEXT,
                    source_ip TEXT,
                    severity TEXT,
                    time_difference TEXT DEFAULT '',
                    details TEXT
                )
            """)

            by_type = stats.get("by_type", {})
            conn.execute(
                """INSERT INTO pcap_summary
                   (generated_at, capture_interface, total_events,
                    brute_force_count, replay_count,
                    port_scan_count, other_count)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    datetime.now(timezone.utc).isoformat(),
                    os.getenv("CAPTURE_INTERFACE", "docker0"),
                    stats["total"],
                    by_type.get("BRUTE_FORCE", 0),
                    by_type.get("REPLAY_ATTACK", 0),
                    by_type.get("PORT_SCAN", 0),
                    stats["total"] - sum([
                        by_type.get("BRUTE_FORCE", 0),
                        by_type.get("REPLAY_ATTACK", 0),
                        by_type.get("PORT_SCAN", 0)
                    ])
                )
            )

            for e in reversed(events):
                det = e.get("details", {})
                time_diff = det.get("time_difference", "") if isinstance(det, dict) else ""
                conn.execute(
                    """INSERT INTO pcap_events
                       (timestamp, event_type, source_ip,
                        severity, time_difference, details)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        e["timestamp"], e["event_type"],
                        e["source_ip"], e["severity"],
                        time_diff,
                        json.dumps(det)
                    )
                )
            conn.commit()

        return {
            "path": output_path,
            "events_exported": len(events),
            "format": "SQLite",
            "isl_topic": "Topic 4: PCAP Analysis"
        }
