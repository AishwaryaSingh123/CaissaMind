"""
TECHNICAL: Tests for IPFingerprinter banned user detection.
PLAIN ENGLISH: Tests IP fingerprinting and ban detection.
Phase: 9 | Sprint: 9-1
"""
import pytest
from unittest.mock import MagicMock
from security.anomaly.ip_fingerprinter import IPFingerprinter


@pytest.fixture
def mock_log():
    return MagicMock()


@pytest.fixture
def fp(mock_log):
    return IPFingerprinter(mock_log)


def test_generate_fingerprint_deterministic(fp):
    """Same inputs always produce same fingerprint."""
    f1 = fp.generate_fingerprint("1.1.1.1", "Mozilla/5.0", "en-US")
    f2 = fp.generate_fingerprint("1.1.1.1", "Mozilla/5.0", "en-US")
    assert f1 == f2
    assert len(f1) == 64  # SHA-256 hex


def test_different_inputs_different_fingerprints(fp):
    """Different IPs produce different fingerprints."""
    f1 = fp.generate_fingerprint("1.1.1.1", "Mozilla/5.0")
    f2 = fp.generate_fingerprint("2.2.2.2", "Mozilla/5.0")
    assert f1 != f2


def test_unbanned_connection_passes(fp):
    """Non-banned fingerprint is allowed."""
    r = fp.check_connection("1.1.1.1", "Mozilla/5.0")
    assert r["is_banned"] is False
    assert r["alert_fired"] is False


def test_banned_fingerprint_detected(fp):
    """Banned fingerprint triggers alert."""
    fingerprint = fp.generate_fingerprint("1.1.1.1", "Mozilla/5.0")
    fp.ban_fingerprint(fingerprint)
    r = fp.check_connection("1.1.1.1", "Mozilla/5.0")
    assert r["is_banned"] is True
    assert r["alert_fired"] is True


def test_ban_ip_works(fp):
    """Banning an IP bans its fingerprint."""
    fp.generate_fingerprint("3.3.3.3", "Chrome/100")
    fp.ban_ip("3.3.3.3")
    r = fp.check_connection("3.3.3.3", "Chrome/100")
    assert r["is_banned"] is True


def test_alert_logged_on_banned_return(fp, mock_log):
    """Alert is logged when banned user returns."""
    fingerprint = fp.generate_fingerprint("4.4.4.4", "Firefox")
    fp.ban_fingerprint(fingerprint)
    fp.check_connection("4.4.4.4", "Firefox")
    mock_log.log_event.assert_called_once()
    kwargs = mock_log.log_event.call_args.kwargs
    assert kwargs["event_type"] == "RETURNING_BANNED_USER"
    assert kwargs["severity"] == "HIGH"


def test_get_stats_structure(fp):
    """Stats returns expected keys."""
    fp.generate_fingerprint("1.1.1.1")
    stats = fp.get_stats()
    assert "total_fingerprints" in stats
    assert "banned_fingerprints" in stats
    assert "tracked_ips" in stats
    assert stats["total_fingerprints"] >= 1
