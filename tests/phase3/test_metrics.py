"""Wave 5 tests for opt-in Prometheus /metrics endpoint."""

from __future__ import annotations

from backend.metrics import normalize_path, reset_metrics_for_tests


def test_metrics_disabled_returns_404(client, monkeypatch):
    monkeypatch.setenv("METRICS_ENABLED", "false")
    reset_metrics_for_tests()
    assert client.get("/metrics").status_code == 404


def test_metrics_enabled_exposes_prometheus_format(client, monkeypatch):
    monkeypatch.setenv("METRICS_ENABLED", "true")
    reset_metrics_for_tests()

    assert client.get("/health").status_code == 200
    res = client.get("/metrics")
    assert res.status_code == 200
    assert "text/plain" in res.headers.get("content-type", "")
    body = res.text
    assert "caissaminds_uptime_seconds" in body
    assert 'caissaminds_http_requests_total{method="GET",path="/health",status="200"} 1' in body
    assert 'caissaminds_http_request_duration_seconds_count{method="GET",path="/health"} 1' in body
    assert "caissaminds_rate_limit_exceeded_total 0" in body


def test_normalize_path_collapses_ids_and_uuids():
    assert normalize_path("/games/42") == "/games/:id"
    assert normalize_path("/coaching/blindspots/123") == "/coaching/blindspots/:id"
    assert normalize_path("/rooms/12345678-1234-1234-1234-1234567890ab/leave") == "/rooms/:id/leave"
