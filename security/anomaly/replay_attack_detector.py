"""
TECHNICAL: Detects WebSocket message replay attacks by maintaining a
           SHA-256 hash of recent message payloads in a sliding window.
           Duplicate hash within REPLAY_WINDOW_SECONDS → alert fired.
           ISL coverage: Topic 7 (Traffic Analysis — PyShark/Wireshark).
PLAIN ENGLISH: Detects when a hacker sends the same message twice to
               cheat — like replaying an old chess move. Every message
               gets a unique fingerprint; if the same fingerprint appears
               twice in a minute it raises an alarm.

"""
import os
import hashlib
import time
import logging
from datetime import datetime, timezone
from collections import OrderedDict
from security.anomaly.anomaly_logger import AnomalyLogger

logger = logging.getLogger("caissaminds.security.replay")

REPLAY_WINDOW_SECONDS = int(os.getenv("REPLAY_WINDOW_SECONDS", "60"))
MAX_HASHES = 10000


class ReplayAttackDetector:
    """
    TECHNICAL: Sliding window SHA-256 dedup using OrderedDict for
               O(1) insertion and ordered eviction.
    PLAIN ENGLISH: Keeps a rolling list of message fingerprints
                   and alerts on duplicates.
    """

    def __init__(
        self,
        anomaly_logger: AnomalyLogger,
        window_seconds: float | None = None,
        max_hashes: int | None = None,
    ):
        """
        TECHNICAL: Initialises hash store and logger reference.
        PLAIN ENGLISH: Sets up the replay detector.
        Phase: 9 | Sprint: 9-1
        """
        self._seen: OrderedDict[str, float] = OrderedDict()
        self._log = anomaly_logger
        self._replay_count = 0
        self._window_seconds = window_seconds
        self._max_hashes = max_hashes

    def check_message(
        self,
        message: str,
        source_ip: str,
        connection_id: str = ""
    ) -> dict:
        """
        TECHNICAL: Hashes UTF-8 encoded message string with SHA-256.
        PLAIN ENGLISH: Checks if this exact message was seen recently.
                       Fires an alarm if yes.
        Returns:
            {is_replay: bool, message_hash: str}
        """
        return self.check_bytes(message.encode(), source_ip, connection_id)

    def check_bytes(
        self,
        payload: bytes,
        source_ip: str,
        connection_id: str = "",
        timestamp: float | None = None,
    ) -> dict:
        """
        TECHNICAL: Hashes raw payload bytes with SHA-256 (no UTF-8 transcoding).
                   Evicts expired entries, then enforces max_hashes FIFO cap
                   before lookup. Does not refresh timestamp or FIFO position
                   on replay match.
        PLAIN ENGLISH: Checks if these exact raw bytes were seen recently.
                       Fires an alarm if yes.
        Returns:
            {is_replay: bool, message_hash: str}
        """
        now = time.time() if timestamp is None else float(timestamp)
        window = REPLAY_WINDOW_SECONDS if self._window_seconds is None else self._window_seconds
        max_hashes = MAX_HASHES if self._max_hashes is None else self._max_hashes
        msg_hash = hashlib.sha256(payload).hexdigest()

        # Evict expired
        expired = [
            h for h, t in self._seen.items()
            if now - t > window
        ]
        for h in expired:
            del self._seen[h]

        # Memory cap
        while len(self._seen) >= max_hashes:
            self._seen.popitem(last=False)

        if msg_hash in self._seen:
            self._replay_count += 1
            orig_t = self._seen[msg_hash]
            age = round(now - orig_t, 3)
            diff_ms = round(age * 1000, 2)
            attack_ts = datetime.fromtimestamp(now, timezone.utc).isoformat()
            orig_ts = datetime.fromtimestamp(orig_t, timezone.utc).isoformat()
            self._log.log_event(
                event_type="REPLAY_ATTACK",
                source_ip=source_ip,
                severity="CRITICAL",
                details={
                    "message_hash": msg_hash[:16] + "...",
                    "connection_id": connection_id,
                    "original_seen_seconds_ago": age,
                    "attack_time": attack_ts,
                    "defense_time": attack_ts,
                    "original_packet_time": orig_ts,
                    "time_difference": f"{diff_ms:.2f}ms",
                    "defense_action": "REPLAY_DROPPED",
                    "total_replays_detected": self._replay_count
                }
            )
            logger.warning(
                f"REPLAY_ATTACK ip={source_ip} "
                f"hash={msg_hash[:12]}... "
                f"seen {age}s ago"
            )
            return {
                "is_replay": True,
                "message_hash": msg_hash,
                "attack_time": attack_ts,
                "defense_time": attack_ts,
                "time_difference": f"{diff_ms:.2f}ms",
                "defense_action": "REPLAY_DROPPED"
            }

        self._seen[msg_hash] = now
        return {"is_replay": False, "message_hash": msg_hash}

    def get_window_size(self) -> int:
        """
        TECHNICAL: Returns current sliding window hash count.
        PLAIN ENGLISH: Returns how many messages are being tracked.
        """
        return len(self._seen)

    def get_replay_count(self) -> int:
        """
        TECHNICAL: Returns total replay attacks detected this session.
        PLAIN ENGLISH: Returns total number of replay attacks caught.
        """
        return self._replay_count
