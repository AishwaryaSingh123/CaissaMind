"""Standalone CLI runner for the fair-play live game companion daemon.

Usage:
  python -m scripts.live_companion_daemon --interval 2.0
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import time

from backend.database.redis_client import get_redis_client
from backend.services.live_game_daemon import LiveGameCompanionDaemon

logging.basicConfig(level=logging.INFO, format="%(asctime)s [DAEMON] %(levelname)s %(message)s")
logger = logging.getLogger("caissaminds.daemon_cli")


def _fetch_watched_sessions() -> list[dict]:
    """Reads active watched game snapshots from Redis (ext_game:* and room:*)."""
    client = get_redis_client()
    if client is None:
        return []
    import json

    sessions: list[dict] = []
    for pattern in ("ext_game:*", "room:*"):
        for key in client.scan_iter(match=pattern, count=100):
            try:
                raw = client.get(key)
                if not raw:
                    continue
                doc = json.loads(raw)
                if isinstance(doc, dict):
                    sessions.append(
                        {
                            "sessionId": doc.get("roomId") or key,
                            "platform": doc.get("platform", "caissaminds"),
                            "moves": doc.get("moves", []),
                            "status": doc.get("status", "active"),
                            "whiteClockMs": doc.get("whiteTimeMs"),
                            "blackClockMs": doc.get("blackTimeMs"),
                            "channels": doc.get("channels") or ([doc["channel"]] if doc.get("channel") else ["telegram"]),
                            "opponentRegistered": bool(doc.get("guestId")),
                        }
                    )
            except Exception as exc:
                logger.debug("Skipping malformed session %s: %s", key, exc)
    return sessions


def main() -> int:
    parser = argparse.ArgumentParser(description="CaissaMinds fair-play live game companion daemon")
    parser.add_argument("--interval", type=float, default=2.0, help="Polling interval in seconds")
    args = parser.parse_args()

    daemon = LiveGameCompanionDaemon(_fetch_watched_sessions, poll_interval_seconds=args.interval)
    daemon.start()

    def _stop(_sig, _frame) -> None:
        daemon.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    logger.info("Companion daemon running (fair-play mode: active games emit sync/clock alerts only).")
    while True:
        time.sleep(1.0)


if __name__ == "__main__":
    raise SystemExit(main())
