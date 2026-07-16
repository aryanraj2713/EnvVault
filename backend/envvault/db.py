"""Request-scoped SQLAlchemy `Session` dependency for FastAPI routers.

Wraps `envvault.database.get_engine()` in a cached `sessionmaker` and
exposes `get_db_session` as a FastAPI dependency that yields one `Session`
per request, closing it afterward.

Full application wiring (running Alembic migrations, selecting the engine
once at startup, etc.) happens in task 17.1; this module only provides the
per-request session dependency that routers implemented ahead of that task
(e.g. the Admin_API auth router) can depend on. Tests override this
dependency with an in-memory session via `app.dependency_overrides`.
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy.orm import Session, sessionmaker

from envvault.config import get_settings
from envvault.database import get_engine


@lru_cache(maxsize=1)
def _get_session_factory() -> sessionmaker[Session]:
    engine = get_engine(get_settings())
    return sessionmaker(bind=engine)


def get_db_session() -> Iterator[Session]:
    """FastAPI dependency yielding one request-scoped `Session`."""

    factory = _get_session_factory()
    db_session = factory()
    try:
        yield db_session
    finally:
        db_session.close()
