"""
TECHNICAL: Tests for PCAPExporter XML and SQLite export.
PLAIN ENGLISH: Tests PCAP export formats for ISL submission.
Phase: 9 | Sprint: 9-1
"""
import os
import sqlite3
import pytest
import xml.etree.ElementTree as ET
from security.anomaly.anomaly_logger import AnomalyLogger
from security.anomaly.pcap_exporter import PCAPExporter


@pytest.fixture
def exporter(tmp_path):
    al = AnomalyLogger(db_path=str(tmp_path / "events.sqlite"))
    al.log_event("BRUTE_FORCE", "1.1.1.1", "HIGH",
                 {"attempts": 12})
    al.log_event("PORT_SCAN", "2.2.2.2", "MEDIUM",
                 {"ports": [22, 80, 443]})
    al.log_event("REPLAY_ATTACK", "3.3.3.3", "CRITICAL",
                 {"hash": "abc123"})
    return PCAPExporter(al)


def test_export_xml_creates_file(exporter, tmp_path):
    path = str(tmp_path / "report.xml")
    result = exporter.export_to_xml(path)
    assert os.path.exists(result["path"])
    assert result["events_exported"] == 3
    assert result["isl_topic"] == "Topic 4: PCAP Analysis"


def test_export_xml_valid_structure(exporter, tmp_path):
    path = str(tmp_path / "report.xml")
    exporter.export_to_xml(path)
    tree = ET.parse(path)
    root = tree.getroot()
    assert root.tag == "pcap_analysis_report"
    assert root.get("isl_topic") == "Topic 4: PCAP Analysis"
    assert root.get("capture_tool") == "PyShark (Wireshark engine)"
    summary = root.find("summary")
    assert summary is not None
    events_el = root.find("captured_events")
    assert len(events_el) == 3


def test_export_sqlite_creates_db(exporter, tmp_path):
    path = str(tmp_path / "summary.sqlite")
    result = exporter.export_to_sqlite_summary(path)
    assert os.path.exists(result["path"])
    assert result["format"] == "SQLite"


def test_export_sqlite_contains_data(exporter, tmp_path):
    path = str(tmp_path / "summary.sqlite")
    exporter.export_to_sqlite_summary(path)
    with sqlite3.connect(path) as conn:
        total = conn.execute(
            "SELECT total_events FROM pcap_summary"
        ).fetchone()[0]
        event_count = conn.execute(
            "SELECT COUNT(*) FROM pcap_events"
        ).fetchone()[0]
    assert total == 3
    assert event_count == 3


def test_export_sqlite_brute_force_count(exporter, tmp_path):
    path = str(tmp_path / "summary.sqlite")
    exporter.export_to_sqlite_summary(path)
    with sqlite3.connect(path) as conn:
        bf = conn.execute(
            "SELECT brute_force_count FROM pcap_summary"
        ).fetchone()[0]
    assert bf == 1
