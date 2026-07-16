import sys
from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context

# Make the `envvault` package importable when Alembic is invoked from the
# `backend/` directory (mirrors `prepend_sys_path = .` in alembic.ini, but
# also covers invocations where the working directory differs).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from envvault.config import get_settings  # noqa: E402
from envvault.models import Base  # noqa: E402

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# `Base.metadata` is the single source of truth for autogenerate, so the
# migration set stays in lockstep with `envvault.models` regardless of
# which backend (PostgreSQL, Turso Cloud, local Turso file) is targeted,
# per Requirement 12.3.
target_metadata = Base.metadata


def _resolve_database_url() -> str:
    """Resolve the SQLAlchemy URL to run migrations against.

    Reads from the app's own config loader (`envvault.config.get_settings`)
    rather than a hardcoded value or a separate `alembic.ini` setting, so
    the exact same migration set applies whether the configured backend is
    PostgreSQL, Turso Cloud, or a local embedded Turso/SQLite file
    (Requirement 12.3). Precedence mirrors the engine factory in
    `envvault.database` (task 2.3): PostgreSQL > Turso Cloud > local file.
    An explicit `-x db_url=...` argument (or the `sqlalchemy.url` value in
    alembic.ini) overrides this resolution, which is useful for pointing
    migrations at a throwaway test database.
    """
    x_args = context.get_x_argument(as_dictionary=True)
    if x_args.get("db_url"):
        return x_args["db_url"]

    ini_url = config.get_main_option("sqlalchemy.url")
    if ini_url and ini_url != "driver://user:pass@localhost/dbname":
        return ini_url

    settings = get_settings()
    if settings.database_url:
        return settings.database_url
    if settings.turso_database_url:
        return settings.turso_database_url
    return f"sqlite:///{settings.turso_db_path}"


# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.
config.set_main_option("sqlalchemy.url", _resolve_database_url())


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=url.startswith("sqlite"),
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            # SQLite (and SQLite-family dialects like Turso/libSQL) can't
            # ALTER a table in place for most schema changes; Alembic's
            # "batch" mode works around this by rebuilding the table under
            # the hood. Harmless (a no-op) for PostgreSQL migrations.
            render_as_batch=connection.dialect.name == "sqlite",
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
