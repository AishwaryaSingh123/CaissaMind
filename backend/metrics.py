"""
Lightweight zero-dependency Prometheus metrics collector.

TECHNICAL: Tracks HTTP request counts (method, normalized path, status),
request duration sum/count, rate-limit (429) hits, and process uptime.
Exposed at GET /metrics in Prometheus text exposition format 0.0.4 when
METRICS_ENABLED=true (returns 404 when disabled).

Wave: 5 | Observability
"""

from __future__ import annotations

import os
import re
import threading
import time
from collections import defaultdict

_START_TIME = time.monotonic()
_lock = threading.Lock()

_http_requests: dict[tuple[str, str, int], int] = defaultdict(int)
_http_duration_sum: dict[tuple[str, str], float] = defaultdict(float)
_http_duration_count: dict[tuple[str, str], int] = defaultdict(int)
_rate_limit_hits = 0

_DYNAMIC_SEGMENT_RE = re.compile(r"/(\d+|[0-9a-fA-F]{8}-[0-9a-fA-F-]{27,}|[A-Za-z0-9_-]{24,})(?=/|$)")


def is_metrics_enabled() -> bool:
    return (os.getenv("METRICS_ENABLED") or "false").strip().lower() == "true"


def normalize_path(path: str) -> str:
    """Prevents unbounded label cardinality from numeric IDs or UUIDs."""
    return _DYNAMIC_SEGMENT_RE.sub("/:id", path)


def record_request(method: str, path: str, status_code: int, duration_seconds: float) -> None:
    global _rate_limit_hits
    norm = normalize_path(path)
    with _lock:
        _http_requests[(method, norm, status_code)] += 1
        _http_duration_sum[(method, norm)] += max(0.0, duration_seconds)
        _http_duration_count[(method, norm)] += 1
        if status_code == 429:
            _rate_limit_hits += 1


def reset_metrics_for_tests() -> None:
    global _rate_limit_hits
    with _lock:
        _http_requests.clear()
        _http_duration_sum.clear()
        _http_duration_count.clear()
        _rate_limit_hits = 0


def render_prometheus() -> str:
    uptime = max(0.0, time.monotonic() - _START_TIME)
    lines = [
        "# HELP caissaminds_uptime_seconds Process uptime in seconds.",
        "# TYPE caissaminds_uptime_seconds gauge",
        f"caissaminds_uptime_seconds {uptime:.3f}",
        "# HELP caissaminds_http_requests_total Total HTTP requests processed.",
        "# TYPE caissaminds_http_requests_total counter",
    ]
    with _lock:
        for (method, path, status), count in sorted(_http_requests.items()):
            lines.append(
                f'caissaminds_http_requests_total{{method="{method}",path="{path}",status="{status}"}} {count}'
            )
        lines.append("# HELP caissaminds_http_request_duration_seconds HTTP request duration summary.")
        lines.append("# TYPE caissaminds_http_request_duration_seconds summary")
        for (method, path), total_dur in sorted(_http_duration_sum.items()):
            cnt = _http_duration_count[(method, path)]
            lines.append(
                f'caissaminds_http_request_duration_seconds_sum{{method="{method}",path="{path}"}} {total_dur:.6f}'
            )
            lines.append(
                f'caissaminds_http_request_duration_seconds_count{{method="{method}",path="{path}"}} {cnt}'
            )
        lines.append("# HELP caissaminds_rate_limit_exceeded_total Total HTTP 429 responses.")
        lines.append("# TYPE caissaminds_rate_limit_exceeded_total counter")
        lines.append(f"caissaminds_rate_limit_exceeded_total {_rate_limit_hits}")
    return "\n".join(lines) + "\n"
