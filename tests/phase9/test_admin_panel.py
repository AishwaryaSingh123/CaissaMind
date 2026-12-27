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


def test_forensics_capture_returns_data(client, admin_headers, monkeypatch, tmp_path):
    """Forensics capture returns system snapshot when network connections are available."""
    from types import SimpleNamespace
    from security.admin_panel.routers import forensics

    monkeypatch.setattr(forensics, "FORENSICS_DIR", str(tmp_path))
    fake_conn = SimpleNamespace(
        fd=3,
        family="AF_INET",
        type="SOCK_STREAM",
        laddr=SimpleNamespace(ip="127.0.0.1", port=9000),
        raddr=None,
        status="LISTEN",
    )
    with patch("security.admin_panel.routers.forensics.psutil.net_connections", return_value=[fake_conn]):
        response = client.get("/admin/forensics/capture", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert "snapshot" in data
    snapshot = data["snapshot"]
    assert "processes" in snapshot
    assert "memory" in snapshot
    assert isinstance(snapshot["processes"], list)
    assert snapshot["network_connections_status"] == "available"
    assert len(snapshot["network_connections"]) == 1
    assert data["isl_topic"] == "Topic 6: Capturing Volatile Data"


def test_forensics_capture_marks_connections_unavailable_on_runtime_error(client, admin_headers, monkeypatch, tmp_path):
    """Forensics capture reports unavailable (never empty/zero) when psutil raises RuntimeError."""
    from security.admin_panel.routers import forensics

    monkeypatch.setattr(forensics, "FORENSICS_DIR", str(tmp_path))
    with patch(
        "security.admin_panel.routers.forensics.psutil.net_connections",
        side_effect=RuntimeError("GetExtendedTcpTable failed"),
    ):
        response = client.get("/admin/forensics/capture", headers=admin_headers)
    assert response.status_code == 200
    snapshot = response.json()["snapshot"]
    assert snapshot["network_connections"] is None
    assert snapshot["network_connections_status"] == "unavailable"
    assert "GetExtendedTcpTable failed" in snapshot["network_connections_error"]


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
    """Traffic endpoint returns exact counts when process socket inspection succeeds."""
    from types import SimpleNamespace
    import psutil

    fake_conns = [
        SimpleNamespace(status=psutil.CONN_ESTABLISHED),
        SimpleNamespace(status=psutil.CONN_ESTABLISHED),
        SimpleNamespace(status=psutil.CONN_LISTEN),
    ]
    with patch.object(psutil.Process, "net_connections", return_value=fake_conns):
        response = client.get("/admin/traffic", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["established_connections"] == 2
    assert data["listening_sockets"] == 1
    assert "wss_connections" not in data
    assert "http_connections" not in data


def test_traffic_metrics_returns_503_when_psutil_runtime_error(client, admin_headers):
    """Traffic endpoint returns 503 (never zeroes) when psutil raises RuntimeError."""
    import psutil

    with patch.object(
        psutil.Process,
        "net_connections",
        side_effect=RuntimeError("GetExtendedTcpTable failed"),
    ):
        response = client.get("/admin/traffic", headers=admin_headers)
    assert response.status_code == 503
    assert "unavailable" in response.json()["detail"].lower()


def test_banned_routes_require_admin_auth(client):
    """All six /admin/banned endpoints must return 401 without an admin JWT."""
    assert client.get("/admin/banned/ips").status_code == 401
    assert client.post("/admin/banned/ips", json={"ip_address": "198.51.100.1", "reason": "test"}).status_code == 401
    assert client.delete("/admin/banned/ips/198.51.100.1").status_code == 401
    assert client.get("/admin/banned/users").status_code == 401
    assert client.post("/admin/banned/users", json={"username": "baduser", "reason": "test"}).status_code == 401
    assert client.delete("/admin/banned/users/baduser").status_code == 401


def test_banned_routes_succeed_with_admin_auth(client, admin_headers, monkeypatch, tmp_path):
    """All six /admin/banned endpoints work with a valid admin JWT."""
    from security.admin_panel.routers import banned
    from security.database.banned_ips import BannedIPStore
    from security.database.banned_users import BannedUserStore

    db_file = str(tmp_path / "bans.sqlite")
    orig_ip, orig_user = banned._ip_store, banned._user_store
    banned.set_stores(BannedIPStore(db_file), BannedUserStore(db_file))
    monkeypatch.setenv("SECURITY_DB_PATH", str(tmp_path / "ban-events.sqlite"))
    try:
        assert client.post(
            "/admin/banned/ips",
            headers=admin_headers,
            json={"ip_address": "198.51.100.42", "reason": "unit test"},
        ).status_code == 200
        ip_list = client.get("/admin/banned/ips", headers=admin_headers)
        assert ip_list.status_code == 200
        assert ip_list.json()["total"] == 1
        assert client.delete("/admin/banned/ips/198.51.100.42", headers=admin_headers).status_code == 200

        assert client.post(
            "/admin/banned/users",
            headers=admin_headers,
            json={"username": "unit_banned_user", "reason": "unit test"},
        ).status_code == 200
        user_list = client.get("/admin/banned/users", headers=admin_headers)
        assert user_list.status_code == 200
        assert user_list.json()["total"] == 1
        assert client.delete("/admin/banned/users/unit_banned_user", headers=admin_headers).status_code == 200
    finally:
        banned.set_stores(orig_ip, orig_user)
