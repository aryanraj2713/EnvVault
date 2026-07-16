"""Unit tests for the Admin_API Project router (envvault.routers.projects).

Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 8.5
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


# --- create -----------------------------------------------------------------


def test_create_project_with_valid_name_succeeds(client, auth_cookies):
    response = client.post("/admin/api/projects", json={"name": "my-app"}, cookies=auth_cookies)

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "my-app"
    assert body["environment_count"] == 0
    assert "id" in body
    assert "created_at" in body


def test_create_project_trims_surrounding_whitespace(client, auth_cookies):
    response = client.post("/admin/api/projects", json={"name": "  my-app  "}, cookies=auth_cookies)

    assert response.status_code == 201
    assert response.json()["name"] == "my-app"


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
def test_create_project_with_invalid_name_returns_422(client, auth_cookies, name):
    response = client.post("/admin/api/projects", json={"name": name}, cookies=auth_cookies)

    assert response.status_code == 422
    assert response.json()["field"] == "name"


@pytest.mark.parametrize("duplicate_name", ["my-app", "MY-APP", "  my-app  ", "My-App"])
def test_create_project_with_duplicate_name_returns_422(client, auth_cookies, duplicate_name):
    first = client.post("/admin/api/projects", json={"name": "my-app"}, cookies=auth_cookies)
    assert first.status_code == 201

    response = client.post("/admin/api/projects", json={"name": duplicate_name}, cookies=auth_cookies)

    assert response.status_code == 422
    assert response.json() == {"field": "name", "message": "Project name is already in use"}


def test_create_project_records_success_audit_log_entry(client, db_session, auth_cookies):
    response = client.post("/admin/api/projects", json={"name": "my-app"}, cookies=auth_cookies)
    project_id = response.json()["id"]

    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor == "alice"
    assert row.action == "project.create"
    assert row.resource_type == "project"
    assert row.resource_id == project_id
    assert row.outcome == "success"


def test_create_project_without_admin_session_returns_401(client):
    response = client.post("/admin/api/projects", json={"name": "my-app"})

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


# --- list ---------------------------------------------------------------


def test_list_projects_returns_created_at_ascending_with_environment_counts(client, db_session, auth_cookies):
    first = client.post("/admin/api/projects", json={"name": "alpha"}, cookies=auth_cookies)
    second = client.post("/admin/api/projects", json={"name": "beta"}, cookies=auth_cookies)
    assert first.status_code == 201 and second.status_code == 201

    alpha_id = first.json()["id"]
    db_session.add(Environment(project_id=alpha_id, name="dev", name_normalized="dev"))
    db_session.add(Environment(project_id=alpha_id, name="prod", name_normalized="prod"))
    db_session.commit()

    response = client.get("/admin/api/projects", cookies=auth_cookies)

    assert response.status_code == 200
    body = response.json()
    assert [p["name"] for p in body] == ["alpha", "beta"]
    assert body[0]["environment_count"] == 2
    assert body[1]["environment_count"] == 0


def test_list_projects_without_admin_session_returns_401(client):
    response = client.get("/admin/api/projects")

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


# --- delete ---------------------------------------------------------------


def test_delete_project_without_confirm_true_is_rejected_and_project_remains(client, db_session, auth_cookies):
    created = client.post("/admin/api/projects", json={"name": "my-app"}, cookies=auth_cookies)
    project_id = created.json()["id"]

    response = client.request(
        "DELETE", f"/admin/api/projects/{project_id}", json={"confirm": False}, cookies=auth_cookies
    )

    assert response.status_code == 422
    assert response.json() == {"message": "Deletion requires explicit confirmation"}
    assert db_session.get(Project, project_id) is not None


def test_delete_project_without_body_is_rejected_and_project_remains(client, db_session, auth_cookies):
    created = client.post("/admin/api/projects", json={"name": "my-app"}, cookies=auth_cookies)
    project_id = created.json()["id"]

    response = client.request("DELETE", f"/admin/api/projects/{project_id}", json={}, cookies=auth_cookies)

    assert response.status_code == 422
    assert db_session.get(Project, project_id) is not None


def test_delete_project_with_confirm_true_removes_project_and_cascades(client, db_session, auth_cookies):
    created = client.post("/admin/api/projects", json={"name": "my-app"}, cookies=auth_cookies)
    project_id = created.json()["id"]

    environment = Environment(project_id=project_id, name="dev", name_normalized="dev")
    db_session.add(environment)
    db_session.commit()

    variable = Variable(
        environment_id=environment.id,
        key="PORT",
        value_plaintext="8080",
        secret_flag=False,
    )
    api_token = APIToken(project_id=project_id, token_hash="hash-value", token_prefix="evt_abcd")
    db_session.add_all([variable, api_token])
    db_session.commit()

    environment_id = environment.id
    variable_id = variable.id
    api_token_id = api_token.id

    response = client.request(
        "DELETE", f"/admin/api/projects/{project_id}", json={"confirm": True}, cookies=auth_cookies
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert db_session.get(Project, project_id) is None
    assert db_session.get(Environment, environment_id) is None
    assert db_session.get(Variable, variable_id) is None
    assert db_session.get(APIToken, api_token_id) is None


def test_delete_project_records_success_audit_log_entry(client, db_session, auth_cookies):
    created = client.post("/admin/api/projects", json={"name": "my-app"}, cookies=auth_cookies)
    project_id = created.json()["id"]
    db_session.query(AuditLog).delete()
    db_session.commit()

    client.request("DELETE", f"/admin/api/projects/{project_id}", json={"confirm": True}, cookies=auth_cookies)

    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor == "alice"
    assert row.action == "project.delete"
    assert row.resource_type == "project"
    assert row.resource_id == project_id
    assert row.outcome == "success"


def test_delete_nonexistent_project_returns_404(client, auth_cookies):
    response = client.request(
        "DELETE", "/admin/api/projects/does-not-exist", json={"confirm": True}, cookies=auth_cookies
    )

    assert response.status_code == 404
    assert response.json() == {"message": "Project not found"}


def test_delete_project_without_admin_session_returns_401(client, db_session, auth_cookies):
    created = client.post("/admin/api/projects", json={"name": "my-app"}, cookies=auth_cookies)
    project_id = created.json()["id"]

    response = client.request("DELETE", f"/admin/api/projects/{project_id}", json={"confirm": True})

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}
