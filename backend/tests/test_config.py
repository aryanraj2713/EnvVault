"""Unit tests for the configuration loader (envvault.config).

Validates: Requirements 12.1, 12.2, 12.5, 12.6, 13.4, 15.1
"""

from __future__ import annotations

import pytest

from envvault.config import (
    DEFAULT_ADMIN_SESSION_TTL_SECONDS,
    DEFAULT_TURSO_DB_PATH,
    Settings,
    get_settings,
)


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """Ensure get_settings() re-reads the environment for every test."""

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_defaults_apply_when_all_env_vars_unset(monkeypatch: pytest.MonkeyPatch):
    for var in (
        "DATABASE_URL",
        "TURSO_DATABASE_URL",
        "TURSO_AUTH_TOKEN",
        "TURSO_DB_PATH",
        "MASTER_KEY",
        "ADMIN_SESSION_TTL_SECONDS",
    ):
        monkeypatch.delenv(var, raising=False)

    settings = Settings()

    assert settings.database_url is None
    assert settings.turso_database_url is None
    assert settings.turso_auth_token is None
    assert settings.turso_db_path == DEFAULT_TURSO_DB_PATH
    assert settings.master_key is None
    assert settings.admin_session_ttl_seconds == DEFAULT_ADMIN_SESSION_TTL_SECONDS


def test_settings_load_from_environment_variables(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pass@host/db")
    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://example.turso.io")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "some-token")
    monkeypatch.setenv("TURSO_DB_PATH", "/custom/path/envvault.db")
    monkeypatch.setenv("MASTER_KEY", "not-validated-here")
    monkeypatch.setenv("ADMIN_SESSION_TTL_SECONDS", "3600")

    settings = Settings()

    assert settings.database_url == "postgresql+psycopg://user:pass@host/db"
    assert settings.turso_database_url == "libsql://example.turso.io"
    assert settings.turso_auth_token == "some-token"
    assert settings.turso_db_path == "/custom/path/envvault.db"
    assert settings.master_key == "not-validated-here"
    assert settings.admin_session_ttl_seconds == 3600


def test_get_settings_reads_environment_once_and_caches(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MASTER_KEY", "first-value")

    first = get_settings()
    assert first.master_key == "first-value"

    # Mutating the environment after the first read must not change the
    # cached settings object returned by subsequent calls without an
    # explicit cache_clear(), confirming config is read once at startup.
    monkeypatch.setenv("MASTER_KEY", "second-value")
    second = get_settings()

    assert second is first
    assert second.master_key == "first-value"


def test_admin_session_ttl_seconds_accepts_integer_string(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ADMIN_SESSION_TTL_SECONDS", "43200")

    settings = Settings()

    assert settings.admin_session_ttl_seconds == 43200
    assert isinstance(settings.admin_session_ttl_seconds, int)
