"""Shared environment setup for Phase 9 security/admin panel tests."""

import os

os.environ.setdefault("JWT_SECRET", "test-only-fake-jwt-secret-phase9")
os.environ.setdefault("SKIP_MONGO_STARTUP", "true")
os.environ.setdefault("ADMIN_USERNAME", "test-admin")
os.environ.setdefault("ADMIN_PASSWORD", "test-only-fake-admin-password")
os.environ.setdefault("ADMIN_JWT_SECRET", "test-only-fake-admin-jwt-secret")
