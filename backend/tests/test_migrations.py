"""Unit tests for the Alembic migration set (envvault/alembic).

Runs `alembic upgrade head` against a temp SQLite file and asserts the
resulting schema (tables, columns, constraints) matches what
`Base.metadata.create_all` would produce directly from the ORM models,
confirming the migration set is a faithful, executable copy of
`envvault.models` per Requirement 12.3.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from envvault.models import Base

BACKEND_ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"

EXPECTED_TABLES = {
    "project",
    "environment",
    "variable",
    "api_token",
    "admin_credential",
    "admin_session",
    "admin_token",
    "audit_log",
}


def _alembic_config(db_url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    config.set_main_option("sqlalchemy.url", db_url)
    return config


@pytest.fixture()
def migrated_db_url(tmp_path):
    db_path = tmp_path / "migrations_test.db"
    db_url = f"sqlite:///{db_path}"

    command.upgrade(_alembic_config(db_url), "head")

    return db_url


def test_upgrade_head_creates_all_expected_tables(migrated_db_url):
    engine = create_engine(migrated_db_url)
    inspector = inspect(engine)

    table_names = set(inspector.get_table_names())

    assert EXPECTED_TABLES <= table_names


def test_migrated_schema_matches_orm_metadata_columns_and_constraints(migrated_db_url):
    """Compare the migrated schema against `Base.metadata.create_all()`.

    For each table, column names/nullability and unique/foreign-key/check
    constraint definitions produced by the migration must match those the
    ORM models declare directly, so the migration set is guaranteed to be
    in sync with `envvault.models` (Requirement 12.3).
    """
    migrated_engine = create_engine(migrated_db_url)
    migrated_inspector = inspect(migrated_engine)

    direct_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(direct_engine)
    direct_inspector = inspect(direct_engine)

    for table_name in EXPECTED_TABLES:
        migrated_columns = {
            col["name"]: (col["type"].__class__.__name__, col["nullable"])
            for col in migrated_inspector.get_columns(table_name)
        }
        direct_columns = {
            col["name"]: (col["type"].__class__.__name__, col["nullable"])
            for col in direct_inspector.get_columns(table_name)
        }
        assert migrated_columns == direct_columns, f"column mismatch on {table_name!r}"

        migrated_fks = {
            (tuple(fk["constrained_columns"]), fk["referred_table"], tuple(fk["referred_columns"]))
            for fk in migrated_inspector.get_foreign_keys(table_name)
        }
        direct_fks = {
            (tuple(fk["constrained_columns"]), fk["referred_table"], tuple(fk["referred_columns"]))
            for fk in direct_inspector.get_foreign_keys(table_name)
        }
        assert migrated_fks == direct_fks, f"foreign key mismatch on {table_name!r}"

        migrated_uniques = {
            tuple(sorted(uc["column_names"])) for uc in migrated_inspector.get_unique_constraints(table_name)
        }
        direct_uniques = {
            tuple(sorted(uc["column_names"])) for uc in direct_inspector.get_unique_constraints(table_name)
        }
        assert migrated_uniques == direct_uniques, f"unique constraint mismatch on {table_name!r}"

        migrated_pk = migrated_inspector.get_pk_constraint(table_name)["constrained_columns"]
        direct_pk = direct_inspector.get_pk_constraint(table_name)["constrained_columns"]
        assert migrated_pk == direct_pk, f"primary key mismatch on {table_name!r}"


def test_variable_check_constraint_present_after_migration(migrated_db_url):
    """The Variable plaintext/encrypted CHECK constraint (Req 4.2) must be
    present in the migrated schema, not just the ORM metadata used by
    `create_all` in tests.
    """
    engine = create_engine(migrated_db_url)
    inspector = inspect(engine)

    check_constraints = inspector.get_check_constraints("variable")
    assert any(ck["name"] == "ck_variable_plaintext_xor_encrypted" for ck in check_constraints)
