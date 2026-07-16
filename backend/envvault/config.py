"""Backend configuration loader.

Reads the server-side environment variables that configure database
selection, secret encryption, and admin session lifetime exactly once at
process startup into a typed ``Settings`` object.

This module intentionally does nothing beyond *loading* configuration:
- Master_Key format validation is implemented separately (task 1.3).
- Database engine selection/fallback is implemented separately (task 2.3).
- Resolving/mounting the Admin_UI static build is implemented separately
  (task 17.1), which reads ``admin_ui_dist_path`` below.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

#: Default location of the local embedded Turso database file when no
#: PostgreSQL or Turso Cloud configuration is provided.
DEFAULT_TURSO_DB_PATH = "/data/envvault.db"

#: Default Admin_Session/Admin_Token expiration window, in seconds (24h),
#: applied when ``ADMIN_SESSION_TTL_SECONDS`` is not set.
DEFAULT_ADMIN_SESSION_TTL_SECONDS = 86400


class Settings(BaseSettings):
    """Typed settings sourced from server-side environment variables.

    Field names are lowercase/snake_case; ``populate_by_name``/env matching
    is case-insensitive, so e.g. ``DATABASE_URL`` populates ``database_url``.
    """

    model_config = SettingsConfigDict(
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str | None = None
    turso_database_url: str | None = None
    turso_auth_token: str | None = None
    turso_db_path: str = DEFAULT_TURSO_DB_PATH
    master_key: str | None = None
    admin_session_ttl_seconds: int = DEFAULT_ADMIN_SESSION_TTL_SECONDS
    admin_ui_dist_path: str | None = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide ``Settings`` instance.

    Cached so that environment variables are read once at startup rather
    than on every access. Call ``get_settings.cache_clear()`` in tests that
    need to reload settings after mutating environment variables.
    """

    return Settings()
