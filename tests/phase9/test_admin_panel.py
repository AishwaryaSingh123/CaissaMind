"""
TECHNICAL: Tests for admin panel endpoints including health check,
           password login, IP whitelist blocking, and forensics capture.
PLAIN ENGLISH: Tests the admin panel security and functionality.
Phase: 9 | Sprint: 9-1
"""
import os
import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient
from security.admin_panel.main import app
from security.admin_panel import auth


@pytest.fixture(autouse=True)
def whitelist_testclient():
    """Add 'testclient' to whitelist so TestClient requests pass IP check."""
    original = auth.IP_WHITELIST[:]
    if "testclient" not in auth.IP_WHITELIST:
        auth.IP_WHITELIST.append("testclient")
    yield
    auth.IP_WHITELIST[:] = original


@pytest.fixture
def client():
    return TestClient(app)


def test_health_check(client):
    """Health endpoint requires no auth."""
    response = client.get("/admin/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "CaissaMinds Admin Panel"


def test_login_wrong_password(client):
    """Wrong password returns 401."""
    response = client.post("/admin/login", json={
        "username": "admin",
        "password": "wrong_password"
    })
    assert response.status_code == 401
    assert "Invalid credentials" in response.json()["detail"]


def test_login_success_with_password_only(client):
    """Successful login requires only the configured admin username and password."""
    response = client.post("/admin/login", json={
        "username": auth.ADMIN_USERNAME,
        "password": auth.ADMIN_PASSWORD,
    })
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"


def test_ip_whitelist_blocks_unknown_ip(client):
    """Non-whitelisted IP gets 403 on protected endpoint."""
    with patch.object(auth, 'get_client_ip', return_value="99.99.99.99"):
        response = client.get("/admin/logs/recent")
    assert response.status_code == 403


def test_2fa_setup_endpoint_is_removed(client):
    """The admin no longer exposes TOTP enrollment."""
    assert client.get("/admin/2fa/setup").status_code == 404


def test_demo_token_endpoint_is_removed(client):
    """An admin session cannot be issued without a password login."""
    assert client.get("/admin/token/demo").status_code == 404


@pytest.fixture
def admin_headers():
    token = auth.create_admin_token(auth.ADMIN_USERNAME)
    return {"Authorization": f"Bearer {token}"}


def test_endpoints_reject_unauthenticated_request(client):
    """Protected endpoints require admin JWT."""
    assert client.get("/admin/forensics/capture").status_code == 401
    assert client.get("/admin/logs/recent").status_code == 401
    assert client.get("/admin/logs/stats").status_code == 401


def test_forensics_capture_returns_data(client, admin_headers):
    """Forensics capture returns system snapshot when authenticated."""
    response = client.get("/admin/forensics/capture", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert "snapshot" in data
    snapshot = data["snapshot"]
    assert "processes" in snapshot
    assert "memory" in snapshot
    assert isinstance(snapshot["processes"], list)
    assert data["isl_topic"] == "Topic 6: Capturing Volatile Data"


def test_logs_recent_returns_events(client, admin_headers):
    """Recent logs endpoint returns event list when authenticated."""
    response = client.get("/admin/logs/recent", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert "events" in data
    assert "count" in data


def test_logs_stats_returns_summary(client, admin_headers):
    """Stats endpoint returns aggregate data when authenticated."""
    response = client.get("/admin/logs/stats", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert "stats" in data
    assert "total" in data["stats"]


def test_traffic_metrics_are_real_process_socket_counts(client, admin_headers):
    response = client.get("/admin/traffic", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data["established_connections"], int)
    assert isinstance(data["listening_sockets"], int)
    assert "wss_connections" not in data
    assert "http_connections" not in data
