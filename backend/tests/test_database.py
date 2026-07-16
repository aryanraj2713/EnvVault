"""Unit tests for the database engine factory (envvault.database.get_engine).

Validates: Requirements 12.1, 12.2, 12.4, 12.5, 12.6, 12.7

Covers every branch of the PostgreSQL > Turso Cloud > local file
precedence flowchart, mocking `create_engine`/connection attempts so no
live PostgreSQL or Turso Cloud instance is required.
"""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import OperationalError

import envvault.database as database
from envvault.config import Settings


def _settings(**overrides) -> Settings:
    defaults = dict(
        database_url=None,
        turso_database_url=None,
        turso_auth_token=None,
        turso_db_path="/tmp/envvault-test.db",
    )
    defaults.update(overrides)
    return Settings(**defaults)


def _fake_engine() -> MagicMock:
    """A MagicMock standing in for a SQLAlchemy Engine whose `.connect()`
    succeeds as a context manager (mirrors `with engine.connect(): ...`).
    """
    engine = MagicMock(name="engine")
    engine.connect.return_value.__enter__.return_value = MagicMock()
    engine.connect.return_value.__exit__.return_value = False
    return engine


def _raising_connect_engine() -> MagicMock:
    """A MagicMock Engine whose `.connect()` raises, simulating an
    unreachable database (e.g. `OperationalError`).
    """
    engine = MagicMock(name="engine")
    engine.connect.side_effect = OperationalError("SELECT 1", {}, Exception("connection refused"))
    return engine


def test_postgres_configured_and_reachable_uses_postgres(monkeypatch: pytest.MonkeyPatch):
    settings = _settings(database_url="postgresql+psycopg://user:pass@host/db")
    pg_engine = _fake_engine()

    def fake_create_engine(url, connect_args=None):
        assert url == settings.database_url
        return pg_engine

    monkeypatch.setattr(database, "create_engine", fake_create_engine)

    result = database.get_engine(settings)

    assert result is pg_engine


def test_postgres_configured_but_unreachable_falls_back_to_local_with_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    settings = _settings(database_url="postgresql+psycopg://user:pass@host/db")
    local_engine = _fake_engine()

    def fake_create_engine(url, connect_args=None):
        if url == settings.database_url:
            return _raising_connect_engine()
        assert url == f"sqlite:///{settings.turso_db_path}"
        return local_engine

    monkeypatch.setattr(database, "create_engine", fake_create_engine)

    with caplog.at_level(logging.WARNING, logger="envvault.database"):
        result = database.get_engine(settings)

    assert result is local_engine
    assert any("PostgreSQL" in r.message or "DATABASE_URL" in r.message for r in caplog.records)


def test_turso_cloud_configured_and_reachable_uses_turso_cloud(monkeypatch: pytest.MonkeyPatch):
    settings = _settings(
        turso_database_url="libsql://example.turso.io",
        turso_auth_token="some-token",
    )
    cloud_engine = _fake_engine()

    def fake_create_engine(url, connect_args=None):
        assert url == f"sqlite+libsql:///{settings.turso_db_path}"
        assert connect_args == {
            "auth_token": "some-token",
            "sync_url": "libsql://example.turso.io",
        }
        return cloud_engine

    monkeypatch.setattr(database, "create_engine", fake_create_engine)

    result = database.get_engine(settings)

    assert result is cloud_engine


def test_turso_cloud_configured_but_unreachable_falls_back_to_local_with_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    settings = _settings(
        turso_database_url="libsql://example.turso.io",
        turso_auth_token="some-token",
    )
    local_engine = _fake_engine()

    def fake_create_engine(url, connect_args=None):
        if connect_args:
            return _raising_connect_engine()
        assert url == f"sqlite:///{settings.turso_db_path}"
        return local_engine

    monkeypatch.setattr(database, "create_engine", fake_create_engine)

    with caplog.at_level(logging.WARNING, logger="envvault.database"):
        result = database.get_engine(settings)

    assert result is local_engine
    assert any("Turso Cloud" in r.message for r in caplog.records)


@pytest.mark.parametrize(
    "overrides",
    [
        {"turso_database_url": "libsql://example.turso.io", "turso_auth_token": None},
        {"turso_database_url": None, "turso_auth_token": "some-token"},
    ],
)
def test_only_one_turso_cloud_var_set_falls_back_to_local_with_warning(
    overrides, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    settings = _settings(**overrides)
    local_engine = _fake_engine()

    def fake_create_engine(url, connect_args=None):
        assert url == f"sqlite:///{settings.turso_db_path}"
        return local_engine

    monkeypatch.setattr(database, "create_engine", fake_create_engine)

    with caplog.at_level(logging.WARNING, logger="envvault.database"):
        result = database.get_engine(settings)

    assert result is local_engine
    assert any("incomplete" in r.message.lower() for r in caplog.records)


def test_neither_configured_uses_local_directly_without_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    settings = _settings()
    local_engine = _fake_engine()

    def fake_create_engine(url, connect_args=None):
        assert url == f"sqlite:///{settings.turso_db_path}"
        return local_engine

    monkeypatch.setattr(database, "create_engine", fake_create_engine)

    with caplog.at_level(logging.WARNING, logger="envvault.database"):
        result = database.get_engine(settings)

    assert result is local_engine
    assert caplog.records == []


def test_postgres_takes_precedence_over_turso_cloud_when_both_configured(
    monkeypatch: pytest.MonkeyPatch,
):
    """Req 12.2: PostgreSQL configuration takes precedence over Turso Cloud
    configuration when both are provided, and a PostgreSQL failure falls
    back all the way to local (not to Turso Cloud) per Req 12.4.
    """
    settings = _settings(
        database_url="postgresql+psycopg://user:pass@host/db",
        turso_database_url="libsql://example.turso.io",
        turso_auth_token="some-token",
    )
    local_engine = _fake_engine()
    seen_urls = []

    def fake_create_engine(url, connect_args=None):
        seen_urls.append(url)
        if url == settings.database_url:
            return _raising_connect_engine()
        assert url == f"sqlite:///{settings.turso_db_path}"
        return local_engine

    monkeypatch.setattr(database, "create_engine", fake_create_engine)

    result = database.get_engine(settings)

    assert result is local_engine
    # Turso Cloud must never be attempted once PostgreSQL was configured.
    assert not any("libsql" in url for url in seen_urls)
