"""
TECHNICAL: Tests for AnomalyLogger using tmp_path SQLite.
PLAIN ENGLISH: Tests security event logging and export.
Phase: 9 | Sprint: 9-1
"""
import os
import json
import pytest
import xml.etree.ElementTree as ET
from security.anomaly.anomaly_logger import AnomalyLogger


@pytest.fixture
def al(tmp_path):
    return AnomalyLogger(db_path=str(tmp_path / "test.sqlite"))


def test_log_event_persists(al):
    al.log_event("BRUTE_FORCE", "1.2.3.4", "HIGH",
                 {"attempts": 10})
    events = al.get_recent_events(10)
    assert len(events) == 1
    assert events[0]["event_type"] == "BRUTE_FORCE"
    assert events[0]["source_ip"] == "1.2.3.4"


def test_get_recent_events_ordered(al):
    for i in range(3):
        al.log_event(f"EVENT_{i}", "1.1.1.1", "LOW", {})
    events = al.get_recent_events(3)
    assert events[0]["event_type"] == "EVENT_2"


def test_get_stats_counts(al):
    al.log_event("BRUTE_FORCE", "1.1.1.1", "HIGH", {})
    al.log_event("PORT_SCAN", "2.2.2.2", "MEDIUM", {})
    al.log_event("BRUTE_FORCE", "3.3.3.3", "HIGH", {})
    stats = al.get_stats()
    assert stats["total"] == 3
    assert stats["by_type"]["BRUTE_FORCE"] == 2
    assert stats["by_severity"]["HIGH"] == 2


def test_export_xml_valid(al, tmp_path):
    al.log_event("PORT_SCAN", "10.0.0.1", "MEDIUM",
                 {"ports": [22, 80]})
    xml_path = str(tmp_path / "events.xml")
    result = al.export_xml(xml_path)
    assert os.path.exists(result)
    tree = ET.parse(result)
    root = tree.getroot()
    assert root.tag == "security_events"
    assert len(root) >= 1
    assert root.get("application") == "CaissaMinds"


def test_export_xml_contains_event_data(al, tmp_path):
    al.log_event("REPLAY_ATTACK", "5.5.5.5", "HIGH",
                 {"hash": "abc123"})
    xml_path = str(tmp_path / "events.xml")
    al.export_xml(xml_path)
    with open(xml_path) as f:
        content = f.read()
    assert "REPLAY_ATTACK" in content
    assert "5.5.5.5" in content


def test_empty_db_returns_empty_list(al):
    assert al.get_recent_events() == []


def test_empty_db_stats(al):
    stats = al.get_stats()
    assert stats["total"] == 0
