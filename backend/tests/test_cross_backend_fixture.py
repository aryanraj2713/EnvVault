"""Demonstrates the shared, parameterized `db_engine`/`db_session`/`client`
fixtures from `conftest.py` running the same test body against both a
Turso-local-style engine and a PostgreSQL engine.

Validates: Requirements 12.3
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from envvault.models import Project


def test_project_round_trips_identically_across_backends(db_session: Session):
    """The same Project create/read body runs once per `db_engine` param.

    Confirms identical schema/behavior across backends per Requirement
    12.3: creating a Project and reading it back yields the same field
    values regardless of which backend `db_session` is bound to.
    """
    project = Project(name="my-app", name_normalized="my-app")
    db_session.add(project)
    db_session.commit()

    fetched = db_session.get(Project, project.id)

    assert fetched is not None
    assert fetched.name == "my-app"
    assert fetched.name_normalized == "my-app"
    assert fetched.created_at is not None


def test_project_uniqueness_constraint_enforced_identically(db_session: Session):
    """The `uq_project_name_normalized` constraint holds on both backends."""
    from sqlalchemy.exc import IntegrityError

    db_session.add(Project(name="dup", name_normalized="dup"))
    db_session.commit()

    db_session.add(Project(name="DUP", name_normalized="dup"))
    try:
        db_session.commit()
        assert False, "expected IntegrityError for duplicate name_normalized"
    except IntegrityError:
        db_session.rollback()


def test_create_project_via_client_round_trips(client, db_session: Session):
    """The `client` fixture (wrapping the parameterized `db_session`) works too."""
    from envvault.admin_credentials import create_admin_credential
    from envvault.admin_sessions import create_admin_session
    from envvault.routers.auth import SESSION_COOKIE_NAME

    credential = create_admin_credential(db_session, "alice", "correct-horse-battery-staple")
    _session_row, raw_session_id = create_admin_session(db_session, credential.id)
    cookies = {SESSION_COOKIE_NAME: raw_session_id}

    response = client.post("/admin/api/projects", json={"name": "cross-backend-app"}, cookies=cookies)

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "cross-backend-app"

    fetched = db_session.get(Project, body["id"])
    assert fetched is not None
    assert fetched.name == "cross-backend-app"
