"""
TECHNICAL: Tests for ReplayAttackDetector hash-window logic.
PLAIN ENGLISH: Tests replay attack detection.
Phase: 9 | Sprint: 9-1
"""
import pytest
from unittest.mock import MagicMock
from security.anomaly.replay_attack_detector import ReplayAttackDetector


@pytest.fixture
def detector():
    return ReplayAttackDetector(MagicMock())


def test_first_message_not_replay(detector):
    r = detector.check_message("move e4", "1.1.1.1")
    assert r["is_replay"] is False


def test_duplicate_message_is_replay(detector):
    detector.check_message("move e4", "1.1.1.1")
    r = detector.check_message("move e4", "1.1.1.1")
    assert r["is_replay"] is True


def test_different_messages_not_replay(detector):
    detector.check_message("move e4", "1.1.1.1")
    r = detector.check_message("move d4", "1.1.1.1")
    assert r["is_replay"] is False


def test_alert_fired_on_replay(detector):
    detector.check_message("payload", "2.2.2.2")
    detector.check_message("payload", "2.2.2.2")
    detector._log.log_event.assert_called_once()
    kwargs = detector._log.log_event.call_args.kwargs
    assert kwargs["event_type"] == "REPLAY_ATTACK"
    assert kwargs["severity"] == "CRITICAL"


def test_replay_count_increments(detector):
    msg = "same message"
    detector.check_message(msg, "3.3.3.3")
    detector.check_message(msg, "3.3.3.3")
    detector.check_message(msg, "3.3.3.3")
    assert detector.get_replay_count() == 2


def test_window_size_tracked(detector):
    detector.check_message("msg1", "1.1.1.1")
    detector.check_message("msg2", "1.1.1.1")
    assert detector.get_window_size() == 2


def test_hash_returned(detector):
    r = detector.check_message("test", "1.1.1.1")
    assert len(r["message_hash"]) == 64
