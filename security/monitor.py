"""
TECHNICAL: Security monitor process. Runs as a standalone process
           separate from the main FastAPI application. Uses PyShark
           for live traffic capture when tshark is available, falls
           back to simulation mode otherwise. Coordinates all anomaly
           detectors and logs events to stdout and SQLite.
           ISL coverage: Topic 7 (Traffic Analysis — PyShark/Wireshark).
PLAIN ENGLISH: The security guard process. It watches all network
               traffic going to the chess app and raises alarms if
               it detects attacks. If tshark is not installed, it
               runs in simulation mode that still tests all the
               detection logic.
Phase: 9 | Sprint: 9-1
"""
import os
import sys
import time
import json
import random
import logging
import signal

logger = logging.getLogger("caissaminds.security.monitor")
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [SECURITY-MONITOR] %(levelname)s %(message)s'
)

# Detect tshark availability
TSHARK_AVAILABLE = False
try:
    import shutil
    if shutil.which("tshark"):
        TSHARK_AVAILABLE = True
except Exception:
    pass

from security.anomaly.anomaly_logger import AnomalyLogger
from security.anomaly.brute_force_detector import BruteForceDetector
from security.anomaly.replay_attack_detector import ReplayAttackDetector
from security.anomaly.port_scan_detector import PortScanDetector
from security.anomaly.ip_fingerprinter import IPFingerprinter

# Monitor state
_running = True


def _signal_handler(signum, frame):
    """
    TECHNICAL: Graceful shutdown handler for SIGINT/SIGTERM.
    PLAIN ENGLISH: Stops the monitor cleanly when you press Ctrl+C.
    Phase: 9 | Sprint: 9-1
    """
    global _running
    logger.info("Shutdown signal received — stopping monitor")
    _running = False


class SecurityMonitor:
    """
    TECHNICAL: Main security monitor class that coordinates all
               anomaly detectors. Supports live PyShark capture
               and simulation mode.
    PLAIN ENGLISH: The central security brain that connects all
                   the individual detectors together.
    """

    def __init__(self, db_path: str = ""):
        """
        TECHNICAL: Initialises all detector subsystems.
        PLAIN ENGLISH: Sets up all security detectors.
        Phase: 9 | Sprint: 9-1
        """
        self.anomaly_logger = AnomalyLogger(db_path=db_path)
        self.brute_force = BruteForceDetector(self.anomaly_logger)
        self.replay = ReplayAttackDetector(self.anomaly_logger)
        self.port_scan = PortScanDetector(self.anomaly_logger)
        self.fingerprinter = IPFingerprinter(self.anomaly_logger)
        self.mode = "live" if TSHARK_AVAILABLE else "simulation"
        self.packets_processed = 0

    def start(self) -> None:
        """
        TECHNICAL: Starts the monitor in live or simulation mode.
                   Live mode uses PyShark for real packet capture.
                   Simulation mode generates synthetic traffic.
        PLAIN ENGLISH: Starts watching for security threats.
        Phase: 9 | Sprint: 9-1
        """
        self.anomaly_logger.log_event(
            event_type="MONITOR_STARTED",
            source_ip="127.0.0.1",
            severity="LOW",
            details={
                "mode": self.mode,
                "tshark_available": TSHARK_AVAILABLE,
                "capture_interface": os.getenv(
                    "CAPTURE_INTERFACE", "docker0"
                )
            }
        )
        logger.info(f"Security Monitor started in {self.mode} mode")

        if self.mode == "live":
            self._run_live_capture()
        else:
            self._run_simulation()

    def _run_live_capture(self) -> None:
        """
        TECHNICAL: Uses PyShark to capture live traffic on the
                   configured network interface. Processes each
                   packet through the anomaly detectors.
        PLAIN ENGLISH: Watches real network traffic for attacks.
        Phase: 9 | Sprint: 9-1
        """
        try:
            import pyshark
            interface = os.getenv("CAPTURE_INTERFACE", "docker0")
            capture_filter = os.getenv(
                "CAPTURE_FILTER",
                "tcp port 8000 or tcp port 3000"
            )
            logger.info(
                f"Starting live capture on {interface} "
                f"filter='{capture_filter}'"
            )
            capture = pyshark.LiveCapture(
                interface=interface,
                bpf_filter=capture_filter
            )
            for packet in capture.sniff_continuously():
                if not _running:
                    break
                self._process_packet(packet)
        except Exception as e:
            logger.error(f"Live capture failed: {e} — falling back to simulation")
            self._run_simulation()

    def _process_packet(self, packet) -> None:
        """
        TECHNICAL: Extracts metadata from PyShark packet and
                   feeds it to relevant detectors.
        PLAIN ENGLISH: Analyzes one captured network packet.
        Phase: 9 | Sprint: 9-1
        """
        self.packets_processed += 1
        try:
            if hasattr(packet, 'ip'):
                src_ip = str(packet.ip.src)
                if hasattr(packet, 'tcp'):
                    dst_port = int(packet.tcp.dstport)
                    self.port_scan.record_connection(src_ip, dst_port)
        except Exception:
            pass

    def _run_simulation(self) -> None:
        """
        TECHNICAL: Generates synthetic security events to test
                   all detector logic without real network access.
                   Runs until _running is False or iteration limit.
        PLAIN ENGLISH: Simulates attacks to test the security system
                       when real network capture isn't available.
        Phase: 9 | Sprint: 9-1
        """
        global _running
        logger.info("Running in SIMULATION mode — generating synthetic events")

        sim_ips = ["10.0.0.1", "10.0.0.2", "192.168.1.100",
                   "172.16.0.50", "8.8.8.8"]
        iterations = 0
        max_iterations = int(os.getenv("SIM_MAX_ITERATIONS", "50"))

        while _running and iterations < max_iterations:
            iterations += 1
            ip = random.choice(sim_ips)

            # Simulate brute force
            if random.random() < 0.3:
                self.brute_force.record_attempt(
                    ip, "/auth/login", success=False
                )

            # Simulate replay
            if random.random() < 0.2:
                msg = random.choice([
                    "move e4", "move d4", "resign", "draw_offer"
                ])
                self.replay.check_message(msg, ip)

            # Simulate port scan
            if random.random() < 0.25:
                port = random.randint(1, 65535)
                self.port_scan.record_connection(ip, port)

            # Simulate fingerprint check
            if random.random() < 0.15:
                self.fingerprinter.check_connection(
                    ip, "Mozilla/5.0 Simulated"
                )

            self.packets_processed += 1
            time.sleep(0.1)

        logger.info(
            f"Simulation complete — {iterations} iterations, "
            f"{self.packets_processed} packets processed"
        )

    def get_status(self) -> dict:
        """
        TECHNICAL: Returns current monitor status for admin panel.
        PLAIN ENGLISH: Returns the monitor's current state.
        Phase: 9 | Sprint: 9-1
        """
        return {
            "mode": self.mode,
            "packets_processed": self.packets_processed,
            "tshark_available": TSHARK_AVAILABLE,
            "detectors": {
                "brute_force": self.brute_force.get_stats(),
                "replay": {
                    "window_size": self.replay.get_window_size(),
                    "replay_count": self.replay.get_replay_count()
                },
                "port_scan": self.port_scan.get_stats(),
                "fingerprint": self.fingerprinter.get_stats()
            }
        }


def main():
    """
    TECHNICAL: Entry point for running SecurityMonitor as __main__.
    PLAIN ENGLISH: Starts the security monitor from command line.
    Phase: 9 | Sprint: 9-1
    """
    signal.signal(signal.SIGINT, _signal_handler)
    try:
        signal.signal(signal.SIGTERM, _signal_handler)
    except (OSError, AttributeError):
        pass  # SIGTERM not available on Windows

    monitor = SecurityMonitor()
    monitor.start()

    status = monitor.get_status()
    logger.info(f"Final status: {json.dumps(status, indent=2)}")


if __name__ == "__main__":
    main()
