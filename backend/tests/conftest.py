"""Shared pytest fixtures for the EnvVault backend test suite.

Provides a **parameterized** `db_engine` fixture (and `db_session`/`client`
fixtures built on top of it) so the same test module can run once against a
local Turso/libSQL-style engine and once against a PostgreSQL engine,
giving executable evidence for Requirement 12.3's cross-backend
equivalence claim ("identical tables, columns, and constraints, and
identical response content for equivalent requests") without writing a
second copy of each test.

Backend selection for the ``"postgresql"`` parameter, in order of
preference:

1. If the optional ``testcontainers`` package (``testcontainers[postgres]``)
   is installed and a Docker daemon is reachable, spin up an ephemeral
   PostgreSQL container automatically for the duration of the test.
2. Otherwise, if the ``POSTGRES_TEST_URL`` environment variable is set
   (e.g. ``postgresql+psycopg://user:pass@host:5432/dbname``, pointing at
   an already-running PostgreSQL instance), connect to that.
3. Otherwise, the ``"postgresql"`` parameterization is skipped (via
   ``pytest.skip``) for any test that depends on
   ``db_engine``/``db_session``/``client``, with a clear reason -- this is
   a clean skip, not an error, so the rest of the suite is unaffected.

See ``pyproject.toml``'s ``[project.optional-dependencies]`` for the
optional ``postgres-test`` extra (``testcontainers[postgres]`` +
``psycopg[binary]``) that enables option 1/2 above.

Note: the ~15 existing test files each define their own local,
non-parameterized, SQLite-only ``db_session``/``client`` fixtures and are
**not** modified by this module -- migrating them to these shared,
parameterized fixtures is tracked separately (task 24.2). This module only
adds the new fixtures and is purely additive.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from envvault.db import get_db_session
from envvault.main import app
from envvault.models import Base

POSTGRES_TEST_URL_ENV_VAR = "POSTGRES_TEST_URL"


def _make_turso_local_engine() -> Engine:
    """In-memory SQLite engine standing in for a local Turso/libSQL file engine.

    Mirrors the fixture shape already duplicated across existing test
    files (in-memory + `StaticPool` + `PRAGMA foreign_keys=ON` on
    connect), so behavior matches what those files already exercise.
    """
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def _try_start_testcontainers_postgres() -> tuple[str, Callable[[], None]] | None:
    """Attempt to start an ephemeral PostgreSQL container via testcontainers.

    Returns an ``(url, stop_callback)`` tuple on success, or ``None`` if
    the optional ``testcontainers`` package isn't installed, or Docker
    isn't reachable / the container fails to start for any reason.
    """
    try:
        from testcontainers.postgres import PostgresContainer  # type: ignore[import-not-found]
    except ImportError:
        return None

    try:
        container = PostgresContainer("postgres:16-alpine")
        container.start()
    except Exception:
        return None

    return container.get_connection_url(), container.stop


def _resolve_postgres_url() -> tuple[str, Callable[[], None] | None]:
    """Resolve a PostgreSQL connection URL for the ``"postgresql"`` param.

    Returns ``(url, stop_callback)``, where ``stop_callback`` is ``None``
    when no container was started (i.e. an externally managed instance is
    being used). Skips the current test (via ``pytest.skip``) if no
    PostgreSQL instance is available at all.
    """
    started = _try_start_testcontainers_postgres()
    if started is not None:
        return started

    env_url = os.environ.get(POSTGRES_TEST_URL_ENV_VAR)
    if env_url:
        return env_url, None

    pytest.skip(
        "PostgreSQL test container not available "
        f"(set {POSTGRES_TEST_URL_ENV_VAR} to enable, or install the "
        "'postgres-test' extra with Docker running to auto-start one)"
    )


@pytest.fixture(params=["turso_local", "postgresql"])
def db_engine(request: pytest.FixtureRequest) -> Iterator[Engine]:
    """Parameterized engine fixture: runs the depending test once per backend.

    Validates: Requirements 12.3
    """
    backend: str = request.param
    stop: Callable[[], None] | None = None

    if backend == "turso_local":
        engine = _make_turso_local_engine()
    else:
        url, stop = _resolve_postgres_url()
        try:
            engine = create_engine(url)
            with engine.connect():
                pass
        except Exception as exc:  # pragma: no cover - depends on local env
            if stop is not None:
                stop()
            pytest.skip(f"PostgreSQL test instance unreachable: {exc}")

    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
        if stop is not None:
            stop()


@pytest.fixture()
def db_session(db_engine: Engine) -> Iterator[Session]:
    """A `Session` bound to whichever engine `db_engine` selected for this run."""
    factory = sessionmaker(bind=db_engine)
    session = factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session: Session) -> Iterator[TestClient]:
    """A `TestClient` with `get_db_session` overridden to use `db_session`."""

    def _override_get_db_session() -> Iterator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_get_db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db_session, None)
