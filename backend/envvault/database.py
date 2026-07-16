"""Database engine factory: PostgreSQL / Turso Cloud / local embedded Turso.

Implements the fixed-precedence resolution described in the design doc's
"Database Configuration and Fallback Logic" flowchart (Requirements 12.1,
12.2, 12.4-12.7):

1. `DATABASE_URL` set -> attempt a PostgreSQL connection. Success -> use
   it. Failure -> log a descriptive warning and fall back all the way to
   the local embedded Turso file (NOT Turso Cloud), per Req 12.2's
   explicit PostgreSQL > Turso Cloud precedence.
2. Else, `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` both set -> attempt a
   Turso Cloud sync connection. Success -> use the synced embedded
   replica. Failure -> log a descriptive warning and fall back to local.
3. Else, exactly one of `TURSO_DATABASE_URL`/`TURSO_AUTH_TOKEN` is set ->
   log a descriptive warning about the incomplete configuration and fall
   back to local.
4. Else (neither set) -> use the local embedded Turso file at
   `settings.turso_db_path` directly, with no warning (this is the
   documented zero-config default, Req 12.1).

A single `get_engine()` call implements this once at process startup and
returns a SQLAlchemy `Engine`; the rest of the application is unaware of
which branch was taken, which is what keeps schema/behavior identical
across backends (Req 12.3).
"""

from __future__ import annotations

import logging

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from envvault.config import Settings

logger = logging.getLogger("envvault.database")


def _attempt_remote_engine(url: str, connect_args: dict | None = None) -> Engine | None:
    """Build an `Engine` for `url` and verify it is actually reachable.

    `create_engine()` alone is lazy: it never opens a connection or even
    imports an optional DBAPI driver's dialect module until first use, so
    it can't reveal an unreachable database or a missing dialect on its
    own. This opens (and immediately closes) a real connection to confirm
    the backend can be reached before committing to it.

    Returns the connected `Engine` on success, or `None` on any failure
    (unreachable host, authentication failure, missing driver/dialect
    package, malformed URL, etc.) so the caller can fall back.
    """
    try:
        engine = create_engine(url, connect_args=connect_args or {})
        with engine.connect():
            pass
    except Exception:
        return None
    return engine


def _local_engine(settings: Settings) -> Engine:
    """Build the local embedded Turso database engine.

    Uses the `sqlite+libsql://` dialect (a real Turso embedded file) when
    the optional `sqlalchemy-libsql` package is installed. When that
    dependency isn't available, falls back to a plain `sqlite:///` URL,
    which is schema/behavior-compatible for the SQLite-family dialect
    used everywhere else in the app.
    """
    try:
        import sqlalchemy_libsql  # noqa: F401
    except ImportError:
        return create_engine(f"sqlite:///{settings.turso_db_path}")
    return create_engine(f"sqlite+libsql:///{settings.turso_db_path}")


def get_engine(settings: Settings) -> Engine:
    """Resolve and return the SQLAlchemy `Engine` for the configured backend.

    Implements the PostgreSQL > Turso Cloud > local file precedence
    described in the module docstring, logging a descriptive warning on
    every fallback path taken (Req 12.4, 12.6, 12.7).
    """
    if settings.database_url:
        engine = _attempt_remote_engine(settings.database_url)
        if engine is not None:
            return engine
        logger.warning(
            "DATABASE_URL is configured but a PostgreSQL connection could "
            "not be established; falling back to the local embedded "
            "Turso database."
        )
        return _local_engine(settings)

    has_turso_url = bool(settings.turso_database_url)
    has_turso_token = bool(settings.turso_auth_token)

    if has_turso_url and has_turso_token:
        engine = _attempt_remote_engine(
            f"sqlite+libsql:///{settings.turso_db_path}",
            connect_args={
                "auth_token": settings.turso_auth_token,
                "sync_url": settings.turso_database_url,
            },
        )
        if engine is not None:
            return engine
        logger.warning(
            "TURSO_DATABASE_URL and TURSO_AUTH_TOKEN are configured but "
            "the Turso Cloud sync could not be established; falling back "
            "to the local embedded Turso database."
        )
        return _local_engine(settings)

    if has_turso_url or has_turso_token:
        logger.warning(
            "Incomplete Turso Cloud configuration: only one of "
            "TURSO_DATABASE_URL/TURSO_AUTH_TOKEN is set (both are "
            "required to use Turso Cloud); falling back to the local "
            "embedded Turso database."
        )
        return _local_engine(settings)

    return _local_engine(settings)
