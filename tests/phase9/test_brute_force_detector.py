"""
TECHNICAL: Tests for BruteForceDetector sliding window logic.
PLAIN ENGLISH: Tests brute force detection with various scenarios.
Phase: 9 | Sprint: 9-1
"""
import pytest
from unittest.mock import MagicMock
from security.anomaly.brute_force_detector import (
    BruteForceDetector, MAX_ATTEMPTS
)


@pytest.fixture
def mock_log():
    return MagicMock()


@pytest.fixture
def detector(mock_log):
    return BruteForceDetector(mock_log)


def test_single_failure_not_blocked(detector):
    r = detector.record_attempt("1.2.3.4", "/auth/login", False)
    assert r["blocked"] is False
    assert r["alert_fired"] is False
    assert r["attempt_count"] == 1


def test_success_clears_history(detector):
    for _ in range(5):
        detector.record_attempt("1.1.1.1", "/auth/login", False)
    r = detector.record_attempt("1.1.1.1", "/auth/login", True)
    assert r["attempt_count"] == 0
    assert not detector.is_blocked("1.1.1.1")


def test_threshold_blocks_ip(detector):
    for _ in range(MAX_ATTEMPTS):
        r = detector.record_attempt("2.2.2.2", "/auth/login", False)
    assert r["blocked"] is True
    assert r["alert_fired"] is True
    assert detector.is_blocked("2.2.2.2")


def test_alert_logged_correctly(detector, mock_log):
    for _ in range(MAX_ATTEMPTS):
        detector.record_attempt("3.3.3.3", "/auth/login", False)
    mock_log.log_event.assert_called_once()
    kwargs = mock_log.log_event.call_args.kwargs
    assert kwargs["event_type"] == "BRUTE_FORCE"
    assert kwargs["severity"] == "HIGH"
    assert kwargs["source_ip"] == "3.3.3.3"


def test_different_ips_independent(detector):
    for _ in range(MAX_ATTEMPTS):
        detector.record_attempt("4.4.4.4", "/auth/login", False)
    r = detector.record_attempt("5.5.5.5", "/auth/login", False)
    assert r["blocked"] is False


def test_unblock_clears_ip(detector):
    for _ in range(MAX_ATTEMPTS):
        detector.record_attempt("6.6.6.6", "/auth/login", False)
    assert detector.is_blocked("6.6.6.6")
    detector.unblock("6.6.6.6")
    assert not detector.is_blocked("6.6.6.6")


def test_get_stats_structure(detector):
    stats = detector.get_stats()
    assert "blocked_ips" in stats
    assert "total_blocked" in stats
    assert "threshold" in stats
    assert stats["threshold"] == MAX_ATTEMPTS
