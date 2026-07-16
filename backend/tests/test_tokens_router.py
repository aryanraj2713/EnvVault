"""Unit tests for the Admin_API API_Token router (envvault.routers.tokens).

Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 7.9
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from envvault.admin_credentials import create_admin_credential
from envvault.admin_sessions import create_admin_session
from envvault.db import get_db_session
from envvault.main import app
from envvault.models import APIToken, AdminCredential, AuditLog, Base, Environment, Project
from envvault.routers.auth import SESSION_COOKIE_NAME


@pytest.fixture()
def db_session():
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

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    session = factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session: Session):
    def _override_get_db_session():
        yield db_session

    app.dependency_overrides[get_db_session] = _override_get_db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db_session, None)


@pytest.fixture()
def admin_credential(db_session: Session) -> AdminCredential:
    return create_admin_credential(db_session, "alice", "correct-horse-battery-staple")


@pytest.fixture()
def auth_cookies(db_session: Session, admin_credential: AdminCredential) -> dict[str, str]:
    _session_row, raw_session_id = create_admin_session(db_session, admin_credential.id)
    return {SESSION_COOKIE_NAME: raw_session_id}


@pytest.fixture()
def project(db_session: Session) -> Project:
    project = Project(name="my-app", name_normalized="my-app")
    db_session.add(project)
    db_session.commit()
    return project


@pytest.fixture()
def environment(db_session: Session, project: Project) -> Environment:
    environment = Environment(project_id=project.id, name="dev", name_normalized="dev")
    db_session.add(environment)
    db_session.commit()
    return environment


# --- create -----------------------------------------------------------------


def test_create_token_with_project_only_scope_succeeds_and_returns_full_value_once(
    client, db_session, project, auth_cookies
):
    response = client.post(f"/admin/api/projects/{project.id}/tokens", json={}, cookies=auth_cookies)

    assert response.status_code == 201
    body = response.json()
    assert body["project_id"] == project.id
    assert body["environment_id"] is None
    assert body["revoked_at"] is None
    assert "id" in body
    assert "created_at" in body
    assert "token_prefix" in body

    raw_token = body["token"]
    assert raw_token.startswith("evt_")
    assert body["token_prefix"] == raw_token[:12]

    # The raw token must never be persisted anywhere: search every APIToken
    # column for the raw value as a substring.
    token_row = db_session.get(APIToken, body["id"])
    assert token_row is not None
    for column in inspect(APIToken).columns:
        value = getattr(token_row, column.key)
        assert raw_token not in str(value)

    # The list endpoint must never re-expose the full value either.
    listed = client.get(f"/admin/api/projects/{project.id}/tokens", cookies=auth_cookies)
    assert raw_token not in listed.text


def test_create_token_with_valid_environment_id_scopes_to_that_environment(
    client, project, environment, auth_cookies
):
    response = client.post(
        f"/admin/api/projects/{project.id}/tokens",
        json={"environment_id": environment.id},
        cookies=auth_cookies,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["project_id"] == project.id
    assert body["environment_id"] == environment.id


def test_create_token_with_environment_id_from_different_project_returns_404(
    client, db_session, project, auth_cookies
):
    other_project = Project(name="other-app", name_normalized="other-app")
    db_session.add(other_project)
    db_session.commit()
    other_environment = Environment(project_id=other_project.id, name="dev", name_normalized="dev")
    db_session.add(other_environment)
    db_session.commit()

    response = client.post(
        f"/admin/api/projects/{project.id}/tokens",
        json={"environment_id": other_environment.id},
        cookies=auth_cookies,
    )

    assert response.status_code == 404
    assert response.json() == {"message": "Environment not found"}


def test_create_token_records_success_audit_log_entry_without_full_token_value(
    client, db_session, project, auth_cookies
):
    response = client.post(f"/admin/api/projects/{project.id}/tokens", json={}, cookies=auth_cookies)
    body = response.json()

    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor == "alice"
    assert row.action == "api_token.create"
    assert row.resource_type == "api_token"
    assert row.resource_id == body["id"]
    assert row.outcome == "success"
    assert body["token"] not in row.resource_id
    assert body["token"] not in row.reason


def test_create_token_under_nonexistent_project_returns_404(client, auth_cookies):
    response = client.post("/admin/api/projects/does-not-exist/tokens", json={}, cookies=auth_cookies)

    assert response.status_code == 404
    assert response.json() == {"message": "Project not found"}


def test_create_token_without_admin_session_returns_401(client, project):
    response = client.post(f"/admin/api/projects/{project.id}/tokens", json={})

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


# --- list ---------------------------------------------------------------


def test_list_tokens_returns_project_wide_and_environment_scoped_without_full_value(
    client, project, environment, auth_cookies
):
    project_wide = client.post(f"/admin/api/projects/{project.id}/tokens", json={}, cookies=auth_cookies)
    scoped = client.post(
        f"/admin/api/projects/{project.id}/tokens",
        json={"environment_id": environment.id},
        cookies=auth_cookies,
    )
    assert project_wide.status_code == 201 and scoped.status_code == 201

    response = client.get(f"/admin/api/projects/{project.id}/tokens", cookies=auth_cookies)

    assert response.status_code == 200
    body = response.json()
    ids = {entry["id"] for entry in body}
    assert ids == {project_wide.json()["id"], scoped.json()["id"]}
    for entry in body:
        assert "token" not in entry
        assert "token_hash" not in entry
        assert "token_prefix" in entry


def test_list_tokens_under_nonexistent_project_returns_404(client, auth_cookies):
    response = client.get("/admin/api/projects/does-not-exist/tokens", cookies=auth_cookies)

    assert response.status_code == 404
    assert response.json() == {"message": "Project not found"}


def test_list_tokens_without_admin_session_returns_401(client, project):
    response = client.get(f"/admin/api/projects/{project.id}/tokens")

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


# --- revoke ---------------------------------------------------------------


def test_revoke_token_marks_revoked_at_and_list_reflects_it(client, project, auth_cookies):
    created = client.post(f"/admin/api/projects/{project.id}/tokens", json={}, cookies=auth_cookies)
    token_id = created.json()["id"]

    response = client.post(f"/admin/api/tokens/{token_id}/revoke", cookies=auth_cookies)

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == token_id
    assert body["revoked_at"] is not None

    listed = client.get(f"/admin/api/projects/{project.id}/tokens", cookies=auth_cookies)
    listed_entry = next(entry for entry in listed.json() if entry["id"] == token_id)
    assert listed_entry["revoked_at"] is not None


def test_revoke_token_records_success_audit_log_entry(client, db_session, project, auth_cookies):
    created = client.post(f"/admin/api/projects/{project.id}/tokens", json={}, cookies=auth_cookies)
    token_id = created.json()["id"]
    db_session.query(AuditLog).delete()
    db_session.commit()

    client.post(f"/admin/api/tokens/{token_id}/revoke", cookies=auth_cookies)

    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor == "alice"
    assert row.action == "api_token.revoke"
    assert row.resource_type == "api_token"
    assert row.resource_id == token_id
    assert row.outcome == "success"


def test_revoke_already_revoked_token_returns_error_without_changing_anything(client, project, auth_cookies):
    created = client.post(f"/admin/api/projects/{project.id}/tokens", json={}, cookies=auth_cookies)
    token_id = created.json()["id"]

    first = client.post(f"/admin/api/tokens/{token_id}/revoke", cookies=auth_cookies)
    assert first.status_code == 200
    first_revoked_at = first.json()["revoked_at"]

    second = client.post(f"/admin/api/tokens/{token_id}/revoke", cookies=auth_cookies)

    assert second.status_code == 409
    assert second.json() == {"message": "API_Token is already revoked"}

    listed = client.get(f"/admin/api/projects/{project.id}/tokens", cookies=auth_cookies)
    listed_entry = next(entry for entry in listed.json() if entry["id"] == token_id)
    assert listed_entry["revoked_at"] == first_revoked_at


def test_revoke_nonexistent_token_returns_404(client, auth_cookies):
    response = client.post("/admin/api/tokens/does-not-exist/revoke", cookies=auth_cookies)

    assert response.status_code == 404
    assert response.json() == {"message": "API_Token not found"}


def test_revoke_token_without_admin_session_returns_401(client, project, auth_cookies):
    created = client.post(f"/admin/api/projects/{project.id}/tokens", json={}, cookies=auth_cookies)
    token_id = created.json()["id"]

    response = client.post(f"/admin/api/tokens/{token_id}/revoke")

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}
