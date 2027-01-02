"""
Fair-play live online game companion daemon.

TECHNICAL: Monitors active game sessions across CaissaMinds rooms and official
public external APIs (Lichess / Chess.com) — works for opponents who do NOT
have a CaissaMinds account. Enforces strict fair-play mode:
  - While status == "active": emits move-sync & clock warnings ONLY (never
    computes or leaks engine evaluations or best moves).
  - Once status == "finished": automatically queues a post-game analysis job
    onto Wave 1's job_queue (Redis Streams / Redpanda / in-memory).

Wave: 6 | Companion daemon
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

from backend.database.redis_client import publish_json
from backend.services.job_queue import enqueue_job

logger = logging.getLogger("caissaminds.live_daemon")


def process_game_snapshot(snapshot: dict[str, Any], previous_move_count: int = 0) -> list[dict[str, Any]]:
    """
    Processes one live game snapshot and emits fair-play-safe companion events.

    Args:
        snapshot: {
            "sessionId": str,
            "platform": "caissaminds" | "lichess" | "chesscom",
            "moves": list[str],
            "status": "active" | "finished",
            "whiteClockMs": int | None,
            "blackClockMs": int | None,
            "channels": list[str],   # e.g. ["telegram", "discord", "whatsapp", "instagram"]
            "opponentRegistered": bool,
        }
    """
    events: list[dict[str, Any]] = []
    session_id = str(snapshot.get("sessionId") or "unknown")
    moves = list(snapshot.get("moves") or [])
    status = str(snapshot.get("status") or "active").lower()
    channels = list(snapshot.get("channels") or ["telegram"])
    now_iso = datetime.now(timezone.utc).isoformat()

    # Move sync notification (fair-play safe — zero engine hints)
    if len(moves) > previous_move_count:
        latest_move = moves[-1]
        evt = {
            "type": "MOVE_SYNC",
            "sessionId": session_id,
            "platform": snapshot.get("platform", "unknown"),
            "move": latest_move,
            "ply": len(moves),
            "opponentRegistered": bool(snapshot.get("opponentRegistered", False)),
            "engineHintIncluded": False,
            "channels": channels,
            "timestamp": now_iso,
        }
        publish_json(f"daemon_events:{session_id}", evt)
        events.append(evt)

    # Low clock alert (< 30s) during active game
    if status == "active":
        for side, key in (("white", "whiteClockMs"), ("black", "blackClockMs")):
            clock_ms = snapshot.get(key)
            if isinstance(clock_ms, (int, float)) and 0 < clock_ms <= 30_000:
                evt = {
                    "type": "CLOCK_WARNING",
                    "sessionId": session_id,
                    "side": side,
                    "remainingMs": int(clock_ms),
                    "channels": channels,
                    "timestamp": now_iso,
                }
                publish_json(f"daemon_events:{session_id}", evt)
                events.append(evt)

    # Post-game analysis ONLY after game is finished (fair-play guaranteed)
    if status == "finished":
        job = enqueue_job(
            "post_game_analysis",
            {
                "sessionId": session_id,
                "platform": snapshot.get("platform", "unknown"),
                "moves": moves,
                "opponentRegistered": bool(snapshot.get("opponentRegistered", False)),
                "channels": channels,
            },
        )
        evt = {
            "type": "POST_GAME_REVIEW_QUEUED",
            "sessionId": session_id,
            "jobId": job["job_id"],
            "channels": channels,
            "timestamp": now_iso,
        }
        publish_json(f"daemon_events:{session_id}", evt)
        events.append(evt)

    return events


class LiveGameCompanionDaemon:
    """In-process or standalone background polling daemon for watched online games."""

    def __init__(
        self,
        fetch_snapshots: Callable[[], list[dict[str, Any]]],
        *,
        poll_interval_seconds: float = 2.0,
    ) -> None:
        self._fetch = fetch_snapshots
        self._interval = max(0.1, float(poll_interval_seconds))
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._seen_move_counts: dict[str, int] = {}
        self._finished_sessions: set[str] = set()
        self.emitted_events: list[dict[str, Any]] = []

    def run_once(self) -> list[dict[str, Any]]:
        emitted: list[dict[str, Any]] = []
        for snap in self._fetch():
            sid = str(snap.get("sessionId") or "")
            if not sid or sid in self._finished_sessions:
                continue
            prev = self._seen_move_counts.get(sid, 0)
            events = process_game_snapshot(snap, previous_move_count=prev)
            self._seen_move_counts[sid] = len(snap.get("moves") or [])
            if str(snap.get("status") or "").lower() == "finished":
                self._finished_sessions.add(sid)
            emitted.extend(events)
        self.emitted_events.extend(emitted)
        return emitted

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop() -> None:
            logger.info("LIVE_DAEMON_STARTED interval=%.2fs", self._interval)
            while not self._stop_event.is_set():
                try:
                    self.run_once()
                except Exception as exc:
                    logger.warning("LIVE_DAEMON_POLL_ERROR: %s", exc)
                self._stop_event.wait(self._interval)
            logger.info("LIVE_DAEMON_STOPPED")

        self._thread = threading.Thread(target=_loop, name="caissaminds-live-daemon", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None
