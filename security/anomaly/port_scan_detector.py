"""
TECHNICAL: Detects port scanning reconnaissance by tracking
           connection attempts to multiple ports from a single IP
           within a time window. A port scan signature is defined
           as connections to more than PORT_SCAN_THRESHOLD distinct
           ports within PORT_SCAN_WINDOW seconds.
           ISL coverage: Topic 1 (Pentesting — Nmap-style detection).
PLAIN ENGLISH: Detects hackers who are scanning the server to find
               open ports (like Nmap does). If the same IP tries to
               connect to too many different ports in a short time,
               it raises an alarm.
Phase: 9 | Sprint: 9-1
"""
import os
import time
import logging
from datetime import datetime, timezone
from collections import defaultdict
from security.anomaly.anomaly_logger import AnomalyLogger

logger = logging.getLogger("caissaminds.security.port_scan")

PORT_SCAN_THRESHOLD = int(os.getenv("PORT_SCAN_THRESHOLD", "15"))
PORT_SCAN_WINDOW = int(os.getenv("PORT_SCAN_WINDOW", "60"))


class PortScanDetector:
    """
    TECHNICAL: Tracks distinct ports accessed per IP in sliding window.
               Alerts when distinct port count exceeds threshold.
    PLAIN ENGLISH: Watches for IPs connecting to many different ports.
    """

    def __init__(self, anomaly_logger: AnomalyLogger):
        """
        TECHNICAL: Initialises per-IP port+timestamp tracking.
        PLAIN ENGLISH: Sets up the port scan detector.
        Phase: 9 | Sprint: 9-1
        """
        # {ip: [(port, timestamp), ...]}
        self._port_hits: dict[str, list[tuple[int, float]]] = \
            defaultdict(list)
        self._log = anomaly_logger

    def record_connection(
        self,
        source_ip: str,
        destination_port: int
    ) -> dict:
        """
        TECHNICAL: Records a port connection attempt. Prunes expired
                   entries. Counts distinct ports in window.
                   Fires MEDIUM alert when threshold crossed.
        PLAIN ENGLISH: Records that an IP tried to connect to a port.
                       Alerts if they are trying too many different ports.
        Returns:
            {is_scan: bool, distinct_ports: int}
        """
        now = time.time()
        cutoff = now - PORT_SCAN_WINDOW

        # Prune expired
        self._port_hits[source_ip] = [
            (p, t) for p, t in self._port_hits[source_ip]
            if t > cutoff
        ]
        self._port_hits[source_ip].append((destination_port, now))

        distinct = len({p for p, _ in self._port_hits[source_ip]})
        is_scan = distinct >= PORT_SCAN_THRESHOLD

        if is_scan:
            ports_seen = sorted(
                {p for p, _ in self._port_hits[source_ip]}
            )
            first_port_t = self._port_hits[source_ip][0][1]
            diff_ms = round((now - first_port_t) * 1000, 2)
            attack_ts = datetime.fromtimestamp(first_port_t, timezone.utc).isoformat()
            defense_ts = datetime.fromtimestamp(now, timezone.utc).isoformat()
            self._log.log_event(
                event_type="PORT_SCAN",
                source_ip=source_ip,
                severity="MEDIUM",
                details={
                    "distinct_ports": distinct,
                    "threshold": PORT_SCAN_THRESHOLD,
                    "window_seconds": PORT_SCAN_WINDOW,
                    "attack_time": attack_ts,
                    "defense_time": defense_ts,
                    "time_difference": f"{diff_ms:.2f}ms",
                    "defense_action": "RECONNAISSANCE_FLAGGED",
                    "ports_sampled": ports_seen[:20]
                }
            )
            logger.warning(
                f"PORT_SCAN_DETECTED ip={source_ip} "
                f"distinct_ports={distinct}"
            )

        return {
            "is_scan": is_scan,
            "distinct_ports": distinct,
            "attack_time": attack_ts if is_scan else None,
            "defense_time": defense_ts if is_scan else None,
            "time_difference": f"{diff_ms:.2f}ms" if is_scan else None,
            "defense_action": "RECONNAISSANCE_FLAGGED" if is_scan else None
        }

    def get_stats(self) -> dict:
        """
        TECHNICAL: Returns tracking summary for admin panel.
        PLAIN ENGLISH: Returns port scan detection statistics.
        Phase: 9 | Sprint: 9-1
        """
        return {
            "tracked_ips": len(self._port_hits),
            "threshold": PORT_SCAN_THRESHOLD,
            "window_seconds": PORT_SCAN_WINDOW
        }
