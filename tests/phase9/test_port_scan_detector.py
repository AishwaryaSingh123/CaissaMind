"""
TECHNICAL: Tests for PortScanDetector sliding window logic.
PLAIN ENGLISH: Tests port scan detection with various scenarios.
Phase: 9 | Sprint: 9-1
"""
import pytest
from unittest.mock import MagicMock
from security.anomaly.port_scan_detector import (
    PortScanDetector, PORT_SCAN_THRESHOLD
)


@pytest.fixture
def mock_log():
    return MagicMock()


@pytest.fixture
def detector(mock_log):
    return PortScanDetector(mock_log)


def test_below_threshold_not_scan(detector):
    """Single port connection is not a scan."""
    r = detector.record_connection("1.1.1.1", 80)
    assert r["is_scan"] is False
    assert r["distinct_ports"] == 1


def test_at_threshold_is_scan(detector):
    """Hitting exactly threshold distinct ports triggers scan."""
    for port in range(PORT_SCAN_THRESHOLD):
        r = detector.record_connection("2.2.2.2", port + 1)
    assert r["is_scan"] is True
    assert r["distinct_ports"] == PORT_SCAN_THRESHOLD


def test_alert_fired_on_scan(detector, mock_log):
    """Alert is logged when scan threshold reached."""
    for port in range(PORT_SCAN_THRESHOLD):
        detector.record_connection("3.3.3.3", port + 100)
    mock_log.log_event.assert_called()
    kwargs = mock_log.log_event.call_args.kwargs
    assert kwargs["event_type"] == "PORT_SCAN"
    assert kwargs["severity"] == "MEDIUM"
    assert kwargs["source_ip"] == "3.3.3.3"


def test_different_ips_independent(detector):
    """One IP scanning does not affect another IP's count."""
    for port in range(PORT_SCAN_THRESHOLD):
        detector.record_connection("4.4.4.4", port + 1)
    r = detector.record_connection("5.5.5.5", 80)
    assert r["is_scan"] is False
    assert r["distinct_ports"] == 1


def test_same_port_repeated_not_scan(detector):
    """Repeated connections to the same port do not trigger scan."""
    for _ in range(20):
        r = detector.record_connection("6.6.6.6", 80)
    assert r["is_scan"] is False
    assert r["distinct_ports"] == 1


def test_get_stats_structure(detector):
    """Stats returns expected keys."""
    stats = detector.get_stats()
    assert "tracked_ips" in stats
    assert "threshold" in stats
    assert "window_seconds" in stats
    assert stats["threshold"] == PORT_SCAN_THRESHOLD
