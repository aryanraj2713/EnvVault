"""Unit tests for AuditLogger (envvault.audit).

Validates: Requirements 4.4, 14.1, 14.2, 15.5
"""

from __future__ import annotations

import inspect

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from envvault.audit import AuditLogger, InvalidAuditOutcome
from envvault.models import AuditLog, Base


@pytest.fixture()
def engine():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture()
def session(engine):
    with Session(engine) as session:
        yield session


def test_record_persists_a_row_with_exactly_the_given_fields(session):
    logger = AuditLogger()

    logger.record(
        session,
        actor="admin-user-1",
        action="variable.reveal",
        resource_type="variable",
        resource_id="variable-123",
        outcome="success",
        reason="admin_requested_reveal",
    )

    rows = session.scalars(select(AuditLog)).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor == "admin-user-1"
    assert row.action == "variable.reveal"
    assert row.resource_type == "variable"
    assert row.resource_id == "variable-123"
    assert row.outcome == "success"
    assert row.reason == "admin_requested_reveal"
    # No unexpected columns: the model only defines these fields plus id
    # and timestamp, both of which are non-secret metadata.
    column_names = {column.name for column in AuditLog.__table__.columns}
    assert column_names == {
        "id",
        "timestamp",
        "actor",
        "action",
        "resource_type",
        "resource_id",
        "outcome",
        "reason",
    }


@pytest.mark.parametrize("outcome", ["success", "unauthorized", "forbidden"])
def test_record_accepts_each_fixed_vocabulary_outcome(session, outcome):
    logger = AuditLogger()

    logger.record(
        session,
        actor="admin-user-1",
        action="project.create",
        resource_type="project",
        resource_id="project-123",
        outcome=outcome,
        reason="ok",
    )

    row = session.scalar(select(AuditLog))
    assert row.outcome == outcome


def test_record_rejects_outcome_outside_fixed_vocabulary(session):
    logger = AuditLogger()

    with pytest.raises(InvalidAuditOutcome):
        logger.record(
            session,
            actor="admin-user-1",
            action="project.create",
            resource_type="project",
            resource_id="project-123",
            outcome="error",  # not in success | unauthorized | forbidden
            reason="ok",
        )

    assert session.scalar(select(AuditLog)) is None


def test_record_public_signature_has_no_secret_value_parameter():
    """The method signature itself must make it structurally impossible to
    pass a raw secret value: there must be no `value`/`plaintext`/`token`/
    `password` parameter anywhere on AuditLogger's public API.
    """

    disallowed_substrings = ("value", "plaintext", "token", "password", "secret")

    for name, member in inspect.getmembers(AuditLogger):
        if name.startswith("_"):
            continue
        if not inspect.isfunction(member):
            continue

        signature = inspect.signature(member)
        for param_name in signature.parameters:
            lowered = param_name.lower()
            assert not any(bad in lowered for bad in disallowed_substrings), (
                f"AuditLogger.{name} has a parameter named {param_name!r} "
                "that looks like it could accept a raw secret value"
            )


def test_record_signature_only_has_expected_structured_fields():
    signature = inspect.signature(AuditLogger.record)
    param_names = set(signature.parameters) - {"self", "db_session"}

    assert param_names == {
        "actor",
        "action",
        "resource_type",
        "resource_id",
        "outcome",
        "reason",
    }
