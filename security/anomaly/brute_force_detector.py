"""
TECHNICAL: Detects brute force attacks using a sliding window counter.
           Tracks failed authentication attempts per IP. Fires alert
           and blocks IP when attempt count exceeds MAX_ATTEMPTS within
           WINDOW_SECONDS. State is in-memory for speed.
           ISL coverage: Topic 1 (Pentesting — Hydra/Medusa/Ncrack
           style attack detection), Topic 5 (Web App Pentesting).
PLAIN ENGLISH: Watches for hackers trying many passwords quickly.
               If the same IP fails to log in more than 10 times
               in 5 minutes, it raises an alarm and blocks them.
"""
import os
import time
import logging
from datetime import datetime, timezone
from collections import defaultdict
from security.anomaly.anomaly_logger import AnomalyLogger

logger = logging.getLogger("caissaminds.security.brute_force")

MAX_ATTEMPTS = int(os.getenv("BRUTE_FORCE_THRESHOLD", "10"))
WINDOW_SECONDS = int(os.getenv("BRUTE_FORCE_WINDOW", "300"))


class BruteForceDetector:
    """
    TECHNICAL: Sliding window brute force detector.
               Maintains per-IP attempt timestamps list.
               Prunes expired entries on each check.
    PLAIN ENGLISH: Counts failed login attempts per IP address
                   and blocks IPs that try too many times.
    """

    def __init__(self, anomaly_logger: AnomalyLogger):
        """
        TECHNICAL: Initialises attempt store and blocked IPs set.
        PLAIN ENGLISH: Sets up the brute force detector.
        """
        self._attempts: dict[str, list[float]] = defaultdict(list)
        self._blocked: set[str] = set()
        self._log = anomaly_logger

    def record_attempt(
        self,
        source_ip: str,
        endpoint: str,
        success: bool
    ) -> dict:
        """
        TECHNICAL: Records auth attempt. Success clears history.
                   Failure adds timestamp to window and checks threshold.
                   Fires HIGH severity alert and blocks IP on threshold breach.
        PLAIN ENGLISH: Records one login attempt. If someone fails
                       too many times in a row, blocks and alerts.
        Returns:
            {blocked: bool, attempt_count: int, alert_fired: bool}
        Phase: 9 | Sprint: 9-1
        """
        if success:
            self._attempts[source_ip].clear()
            return {
                "blocked": False,
                "attempt_count": 0,
                "alert_fired": False
            }

        now = time.time()
        cutoff = now - WINDOW_SECONDS
        self._attempts[source_ip] = [
            t for t in self._attempts[source_ip] if t > cutoff
        ]
        self._attempts[source_ip].append(now)
        count = len(self._attempts[source_ip])
        alert_fired = False

        if count >= MAX_ATTEMPTS:
            self._blocked.add(source_ip)
            alert_fired = True
            first_attempt = self._attempts[source_ip][0]
            diff_ms = round((now - first_attempt) * 1000, 2)
            attack_ts = datetime.fromtimestamp(first_attempt, timezone.utc).isoformat()
            defense_ts = datetime.fromtimestamp(now, timezone.utc).isoformat()
            self._log.log_event(
                event_type="BRUTE_FORCE",
                source_ip=source_ip,
                severity="HIGH",
                details={
                    "attempt_count": count,
                    "endpoint": endpoint,
                    "window_seconds": WINDOW_SECONDS,
                    "threshold": MAX_ATTEMPTS,
                    "attack_time": attack_ts,
                    "defense_time": defense_ts,
                    "time_difference": f"{diff_ms:.2f}ms",
                    "action": "IP_BLOCKED"
                }
            )
            logger.warning(
                f"BRUTE_FORCE_DETECTED ip={source_ip} "
                f"attempts={count} endpoint={endpoint}"
            )

        return {
            "blocked": source_ip in self._blocked,
            "attempt_count": count,
            "alert_fired": alert_fired,
            "attack_time": attack_ts if alert_fired else None,
            "defense_time": defense_ts if alert_fired else None,
            "time_difference": f"{diff_ms:.2f}ms" if alert_fired else None,
        }

    def is_blocked(self, source_ip: str) -> bool:
        """
        TECHNICAL: Returns True if IP is in blocked set.
        PLAIN ENGLISH: Checks if an IP is currently banned.
        Phase: 9 | Sprint: 9-1
        """
        return source_ip in self._blocked

    def unblock(self, source_ip: str) -> None:
        """
        TECHNICAL: Removes IP from blocked set and clears attempt history.
        PLAIN ENGLISH: Manually unblocks an IP address.
        Phase: 9 | Sprint: 9-1
        """
        self._blocked.discard(source_ip)
        self._attempts.pop(source_ip, None)

    def get_stats(self) -> dict:
        """
        TECHNICAL: Returns current detector state for admin panel.
        PLAIN ENGLISH: Returns list of blocked IPs and tracking stats.
        Phase: 9 | Sprint: 9-1
        """
        return {
            "blocked_ips": list(self._blocked),
            "tracked_ips": len(self._attempts),
            "total_blocked": len(self._blocked),
            "threshold": MAX_ATTEMPTS,
            "window_seconds": WINDOW_SECONDS
        }
