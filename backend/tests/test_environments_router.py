"""Unit tests for the Admin_API Environment router (envvault.routers.environments).

Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 8.5
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from envvault.admin_credentials import create_admin_credential
from envvault.admin_sessions import create_admin_session
from envvault.db import get_db_session
from envvault.main import app
from envvault.models import APIToken, AdminCredential, AuditLog, Base, Environment, Project, Variable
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
    proj = Project(name="my-app", name_normalized="my-app")
    db_session.add(proj)
    db_session.commit()
    return proj


@pytest.fixture()
def other_project(db_session: Session) -> Project:
    proj = Project(name="other-app", name_normalized="other-app")
    db_session.add(proj)
    db_session.commit()
    return proj


# --- create -----------------------------------------------------------------


def test_create_environment_with_valid_name_succeeds(client, project, auth_cookies):
    response = client.post(
        f"/admin/api/projects/{project.id}/environments", json={"name": "dev"}, cookies=auth_cookies
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "dev"
    assert body["project_id"] == project.id
    assert "id" in body
    assert "created_at" in body


@pytest.mark.parametrize("name", ["", "has space", "invalid@char", "dotted.name", "x" * 101])
def test_create_environment_with_invalid_name_returns_422(client, project, auth_cookies, name):
    response = client.post(
        f"/admin/api/projects/{project.id}/environments", json={"name": name}, cookies=auth_cookies
    )

    assert response.status_code == 422
    assert response.json()["field"] == "name"


def test_create_environment_allows_hyphens_and_underscores(client, project, auth_cookies):
    response = client.post(
        f"/admin/api/projects/{project.id}/environments",
        json={"name": "my-custom_env-1"},
        cookies=auth_cookies,
    )

    assert response.status_code == 201
    assert response.json()["name"] == "my-custom_env-1"


@pytest.mark.parametrize("duplicate_name", ["dev", "DEV", "Dev"])
def test_create_environment_with_duplicate_name_in_same_project_returns_422(
    client, project, auth_cookies, duplicate_name
):
    first = client.post(
        f"/admin/api/projects/{project.id}/environments", json={"name": "dev"}, cookies=auth_cookies
    )
    assert first.status_code == 201

    response = client.post(
        f"/admin/api/projects/{project.id}/environments",
        json={"name": duplicate_name},
        cookies=auth_cookies,
    )

    assert response.status_code == 422
    assert response.json() == {
        "field": "name",
        "message": "Environment name is already in use within this Project",
    }


def test_create_environment_with_same_name_in_different_project_succeeds(
    client, project, other_project, auth_cookies
):
    first = client.post(
        f"/admin/api/projects/{project.id}/environments", json={"name": "dev"}, cookies=auth_cookies
    )
    assert first.status_code == 201

    response = client.post(
        f"/admin/api/projects/{other_project.id}/environments",
        json={"name": "dev"},
        cookies=auth_cookies,
    )

    assert response.status_code == 201
    assert response.json()["project_id"] == other_project.id


def test_create_environment_records_success_audit_log_entry(client, db_session, project, auth_cookies):
    response = client.post(
        f"/admin/api/projects/{project.id}/environments", json={"name": "dev"}, cookies=auth_cookies
    )
    environment_id = response.json()["id"]

    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor == "alice"
    assert row.action == "environment.create"
    assert row.resource_type == "environment"
    assert row.resource_id == environment_id
    assert row.outcome == "success"


def test_create_environment_under_nonexistent_project_returns_404(client, auth_cookies):
    response = client.post(
        "/admin/api/projects/does-not-exist/environments", json={"name": "dev"}, cookies=auth_cookies
    )

    assert response.status_code == 404
    assert response.json() == {"message": "Project not found"}


def test_create_environment_without_admin_session_returns_401(client, project):
    response = client.post(f"/admin/api/projects/{project.id}/environments", json={"name": "dev"})

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


# --- list ---------------------------------------------------------------


def test_list_environments_scoped_to_requested_project_only(client, project, other_project, auth_cookies):
    client.post(f"/admin/api/projects/{project.id}/environments", json={"name": "dev"}, cookies=auth_cookies)
    client.post(f"/admin/api/projects/{project.id}/environments", json={"name": "prod"}, cookies=auth_cookies)
    client.post(
        f"/admin/api/projects/{other_project.id}/environments", json={"name": "staging"}, cookies=auth_cookies
    )

    response = client.get(f"/admin/api/projects/{project.id}/environments", cookies=auth_cookies)

    assert response.status_code == 200
    body = response.json()
    assert [e["name"] for e in body] == ["dev", "prod"]
    assert all(e["project_id"] == project.id for e in body)

    other_response = client.get(f"/admin/api/projects/{other_project.id}/environments", cookies=auth_cookies)
    assert [e["name"] for e in other_response.json()] == ["staging"]


def test_list_environments_under_nonexistent_project_returns_404(client, auth_cookies):
    response = client.get("/admin/api/projects/does-not-exist/environments", cookies=auth_cookies)

    assert response.status_code == 404
    assert response.json() == {"message": "Project not found"}


def test_list_environments_without_admin_session_returns_401(client, project):
    response = client.get(f"/admin/api/projects/{project.id}/environments")

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


# --- delete ---------------------------------------------------------------


def test_delete_environment_without_confirm_true_is_rejected_and_environment_remains(
    client, db_session, project, auth_cookies
):
    created = client.post(
        f"/admin/api/projects/{project.id}/environments", json={"name": "dev"}, cookies=auth_cookies
    )
    environment_id = created.json()["id"]

    response = client.request(
        "DELETE",
        f"/admin/api/environments/{environment_id}",
        json={"confirm": False},
        cookies=auth_cookies,
    )

    assert response.status_code == 422
    assert response.json() == {"message": "Deletion requires explicit confirmation"}
    assert db_session.get(Environment, environment_id) is not None


def test_delete_environment_with_confirm_true_removes_environment_and_cascades(
    client, db_session, project, auth_cookies
):
    created = client.post(
        f"/admin/api/projects/{project.id}/environments", json={"name": "dev"}, cookies=auth_cookies
    )
    environment_id = created.json()["id"]

    variable = Variable(
        environment_id=environment_id,
        key="PORT",
        value_plaintext="8080",
        secret_flag=False,
    )
    api_token = APIToken(
        project_id=project.id,
        environment_id=environment_id,
        token_hash="hash-value",
        token_prefix="evt_abcd",
    )
    db_session.add_all([variable, api_token])
    db_session.commit()

    variable_id = variable.id
    api_token_id = api_token.id

    response = client.request(
        "DELETE",
        f"/admin/api/environments/{environment_id}",
        json={"confirm": True},
        cookies=auth_cookies,
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert db_session.get(Environment, environment_id) is None
    assert db_session.get(Variable, variable_id) is None
    assert db_session.get(APIToken, api_token_id) is None


def test_delete_environment_records_success_audit_log_entry(client, db_session, project, auth_cookies):
    created = client.post(
        f"/admin/api/projects/{project.id}/environments", json={"name": "dev"}, cookies=auth_cookies
    )
    environment_id = created.json()["id"]
    db_session.query(AuditLog).delete()
    db_session.commit()

    client.request(
        "DELETE",
        f"/admin/api/environments/{environment_id}",
        json={"confirm": True},
        cookies=auth_cookies,
    )

    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor == "alice"
    assert row.action == "environment.delete"
    assert row.resource_type == "environment"
    assert row.resource_id == environment_id
    assert row.outcome == "success"


def test_delete_nonexistent_environment_returns_404(client, auth_cookies):
    response = client.request(
        "DELETE", "/admin/api/environments/does-not-exist", json={"confirm": True}, cookies=auth_cookies
    )

    assert response.status_code == 404
    assert response.json() == {"message": "Environment not found"}


def test_delete_environment_without_admin_session_returns_401(client, db_session, project, auth_cookies):
    created = client.post(
        f"/admin/api/projects/{project.id}/environments", json={"name": "dev"}, cookies=auth_cookies
    )
    environment_id = created.json()["id"]

    response = client.request("DELETE", f"/admin/api/environments/{environment_id}", json={"confirm": True})

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}
