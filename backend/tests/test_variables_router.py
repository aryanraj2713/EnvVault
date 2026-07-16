"""Unit tests for the Admin_API Variable router (envvault.routers.variables).

Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 4.1,
4.2, 4.3, 4.8, 4.9
"""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from envvault.admin_credentials import create_admin_credential
from envvault.admin_sessions import create_admin_session
from envvault.config import get_settings
from envvault.db import get_db_session
from envvault.encryption import EncryptionService
from envvault.main import app
from envvault.models import AdminCredential, AuditLog, Base, Environment, Project, Variable
from envvault.routers.auth import SESSION_COOKIE_NAME

VALID_MASTER_KEY = Fernet.generate_key().decode("ascii")


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """Ensure get_settings() re-reads the environment for every test."""

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def master_key_configured(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MASTER_KEY", VALID_MASTER_KEY)
    get_settings.cache_clear()
    yield VALID_MASTER_KEY


@pytest.fixture()
def master_key_absent(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("MASTER_KEY", raising=False)
    get_settings.cache_clear()
    yield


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
def environment(db_session: Session, project: Project) -> Environment:
    env = Environment(project_id=project.id, name="dev", name_normalized="dev")
    db_session.add(env)
    db_session.commit()
    return env


@pytest.fixture()
def other_environment(db_session: Session, project: Project) -> Environment:
    env = Environment(project_id=project.id, name="prod", name_normalized="prod")
    db_session.add(env)
    db_session.commit()
    return env


# --- create -----------------------------------------------------------------


def test_create_non_secret_variable_succeeds_and_stores_plaintext(
    client, db_session, environment, auth_cookies, master_key_configured
):
    response = client.post(
        f"/admin/api/environments/{environment.id}/variables",
        json={"key": "PORT", "value": "8080", "secret_flag": False},
        cookies=auth_cookies,
    )

    assert response.status_code == 201
    body = response.json()
    assert body == {"id": body["id"], "key": "PORT", "value": "8080", "secret_flag": False}

    stored = db_session.get(Variable, body["id"])
    assert stored.value_plaintext == "8080"
    assert stored.value_encrypted is None


def test_create_secret_variable_succeeds_and_stores_encrypted_value(
    client, db_session, environment, auth_cookies, master_key_configured
):
    response = client.post(
        f"/admin/api/environments/{environment.id}/variables",
        json={"key": "API_KEY", "value": "super-secret", "secret_flag": True},
        cookies=auth_cookies,
    )

    assert response.status_code == 201
    body = response.json()
    assert body == {"id": body["id"], "key": "API_KEY", "value": "super-secret", "secret_flag": True}

    stored = db_session.get(Variable, body["id"])
    assert stored.value_plaintext is None
    assert stored.value_encrypted is not None
    assert stored.value_encrypted != "super-secret"

    decrypted = EncryptionService(master_key_configured).decrypt(stored.value_encrypted)
    assert decrypted == "super-secret"


def test_create_variable_defaults_secret_flag_to_false_when_omitted(
    client, db_session, environment, auth_cookies, master_key_configured
):
    response = client.post(
        f"/admin/api/environments/{environment.id}/variables",
        json={"key": "PORT", "value": "8080"},
        cookies=auth_cookies,
    )

    assert response.status_code == 201
    assert response.json()["secret_flag"] is False


@pytest.mark.parametrize(
    "key",
    ["", "   ", "has space", "invalid-hyphen", "invalid.dot", "x" * 256],
)
def test_create_variable_with_invalid_key_returns_422(client, environment, auth_cookies, key):
    response = client.post(
        f"/admin/api/environments/{environment.id}/variables",
        json={"key": key, "value": "v"},
        cookies=auth_cookies,
    )

    assert response.status_code == 422
    assert response.json()["field"] == "key"


def test_create_variable_with_too_long_value_returns_422(client, environment, auth_cookies):
    response = client.post(
        f"/admin/api/environments/{environment.id}/variables",
        json={"key": "TOO_LONG", "value": "x" * 65537},
        cookies=auth_cookies,
    )

    assert response.status_code == 422
    assert response.json()["field"] == "value"


def test_create_variable_with_duplicate_key_in_same_environment_returns_422(
    client, environment, auth_cookies
):
    first = client.post(
        f"/admin/api/environments/{environment.id}/variables",
        json={"key": "PORT", "value": "8080"},
        cookies=auth_cookies,
    )
    assert first.status_code == 201

    response = client.post(
        f"/admin/api/environments/{environment.id}/variables",
        json={"key": "PORT", "value": "9090"},
        cookies=auth_cookies,
    )

    assert response.status_code == 422
    assert response.json() == {"field": "key", "message": "Key is already in use within this Environment"}


def test_create_variable_key_uniqueness_is_case_sensitive(client, environment, auth_cookies):
    first = client.post(
        f"/admin/api/environments/{environment.id}/variables",
        json={"key": "PORT", "value": "8080"},
        cookies=auth_cookies,
    )
    assert first.status_code == 201

    response = client.post(
        f"/admin/api/environments/{environment.id}/variables",
        json={"key": "port", "value": "9090"},
        cookies=auth_cookies,
    )

    assert response.status_code == 201


def test_create_variable_under_nonexistent_environment_returns_404(client, auth_cookies):
    response = client.post(
        "/admin/api/environments/does-not-exist/variables",
        json={"key": "PORT", "value": "8080"},
        cookies=auth_cookies,
    )

    assert response.status_code == 404
    assert response.json() == {"message": "Environment not found"}


def test_create_variable_records_success_audit_log_entry_without_secret_content(
    client, db_session, environment, auth_cookies, master_key_configured
):
    response = client.post(
        f"/admin/api/environments/{environment.id}/variables",
        json={"key": "API_KEY", "value": "super-secret", "secret_flag": True},
        cookies=auth_cookies,
    )
    variable_id = response.json()["id"]

    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor == "alice"
    assert row.action == "variable.create"
    assert row.resource_type == "variable"
    assert row.resource_id == variable_id
    assert row.outcome == "success"
    assert "super-secret" not in row.reason
    assert "super-secret" not in row.resource_id


def test_create_secret_variable_without_master_key_returns_503(
    client, environment, auth_cookies, master_key_absent
):
    response = client.post(
        f"/admin/api/environments/{environment.id}/variables",
        json={"key": "API_KEY", "value": "super-secret", "secret_flag": True},
        cookies=auth_cookies,
    )

    assert response.status_code == 503
    assert response.json() == {"message": "Master key is not configured"}


def test_create_variable_without_admin_session_returns_401(client, environment):
    response = client.post(
        f"/admin/api/environments/{environment.id}/variables",
        json={"key": "PORT", "value": "8080"},
    )

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


# --- update -------------------------------------------------------------


def _create_variable(client, auth_cookies, environment, key="PORT", value="8080", secret_flag=False):
    response = client.post(
        f"/admin/api/environments/{environment.id}/variables",
        json={"key": key, "value": value, "secret_flag": secret_flag},
        cookies=auth_cookies,
    )
    assert response.status_code == 201
    return response.json()


def test_update_variable_value_persists(client, db_session, environment, auth_cookies, master_key_configured):
    created = _create_variable(client, auth_cookies, environment)

    response = client.put(
        f"/admin/api/variables/{created['id']}",
        json={"value": "9090", "secret_flag": False},
        cookies=auth_cookies,
    )

    assert response.status_code == 200
    assert response.json() == {"id": created["id"], "key": "PORT", "value": "9090", "secret_flag": False}
    stored = db_session.get(Variable, created["id"])
    assert stored.value_plaintext == "9090"


def test_update_variable_with_matching_key_succeeds(client, environment, auth_cookies, master_key_configured):
    created = _create_variable(client, auth_cookies, environment)

    response = client.put(
        f"/admin/api/variables/{created['id']}",
        json={"key": "PORT", "value": "9090", "secret_flag": False},
        cookies=auth_cookies,
    )

    assert response.status_code == 200
    assert response.json()["value"] == "9090"


def test_update_variable_with_different_key_returns_422_and_key_unchanged(
    client, db_session, environment, auth_cookies, master_key_configured
):
    created = _create_variable(client, auth_cookies, environment)

    response = client.put(
        f"/admin/api/variables/{created['id']}",
        json={"key": "OTHER_KEY", "value": "9090", "secret_flag": False},
        cookies=auth_cookies,
    )

    assert response.status_code == 422
    assert response.json() == {
        "field": "key",
        "message": "A Variable's Key cannot be changed after creation",
    }
    stored = db_session.get(Variable, created["id"])
    assert stored.key == "PORT"
    assert stored.value_plaintext == "8080"


def test_update_variable_with_too_long_value_returns_422(client, environment, auth_cookies, master_key_configured):
    created = _create_variable(client, auth_cookies, environment)

    response = client.put(
        f"/admin/api/variables/{created['id']}",
        json={"value": "x" * 65537, "secret_flag": False},
        cookies=auth_cookies,
    )

    assert response.status_code == 422
    assert response.json()["field"] == "value"


def test_update_variable_toggling_secret_flag_false_to_true_encrypts(
    client, db_session, environment, auth_cookies, master_key_configured
):
    created = _create_variable(client, auth_cookies, environment, value="plain-value", secret_flag=False)

    response = client.put(
        f"/admin/api/variables/{created['id']}",
        json={"value": "plain-value", "secret_flag": True},
        cookies=auth_cookies,
    )

    assert response.status_code == 200
    assert response.json()["secret_flag"] is True

    stored = db_session.get(Variable, created["id"])
    assert stored.value_plaintext is None
    assert stored.value_encrypted is not None
    assert EncryptionService(master_key_configured).decrypt(stored.value_encrypted) == "plain-value"


def test_update_variable_toggling_secret_flag_true_to_false_decrypts(
    client, db_session, environment, auth_cookies, master_key_configured
):
    created = _create_variable(client, auth_cookies, environment, value="secret-value", secret_flag=True)

    response = client.put(
        f"/admin/api/variables/{created['id']}",
        json={"value": "secret-value", "secret_flag": False},
        cookies=auth_cookies,
    )

    assert response.status_code == 200
    assert response.json()["secret_flag"] is False

    stored = db_session.get(Variable, created["id"])
    assert stored.value_plaintext == "secret-value"
    assert stored.value_encrypted is None


def test_update_variable_records_success_audit_log_entry_without_secret_content(
    client, db_session, environment, auth_cookies, master_key_configured
):
    created = _create_variable(client, auth_cookies, environment, value="plain-value", secret_flag=False)
    db_session.query(AuditLog).delete()
    db_session.commit()

    client.put(
        f"/admin/api/variables/{created['id']}",
        json={"value": "new-secret-value", "secret_flag": True},
        cookies=auth_cookies,
    )

    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor == "alice"
    assert row.action == "variable.update"
    assert row.resource_type == "variable"
    assert row.resource_id == created["id"]
    assert row.outcome == "success"
    assert "new-secret-value" not in row.reason
    assert "new-secret-value" not in row.resource_id


def test_update_secret_variable_without_master_key_returns_503(
    client, environment, auth_cookies, master_key_configured
):
    created = _create_variable(client, auth_cookies, environment, value="plain-value", secret_flag=False)

    get_settings.cache_clear()
    import os

    old = os.environ.pop("MASTER_KEY", None)
    try:
        get_settings.cache_clear()
        response = client.put(
            f"/admin/api/variables/{created['id']}",
            json={"value": "plain-value", "secret_flag": True},
            cookies=auth_cookies,
        )
    finally:
        if old is not None:
            os.environ["MASTER_KEY"] = old
        get_settings.cache_clear()

    assert response.status_code == 503
    assert response.json() == {"message": "Master key is not configured"}


def test_update_nonexistent_variable_returns_404(client, auth_cookies):
    response = client.put(
        "/admin/api/variables/does-not-exist",
        json={"value": "v", "secret_flag": False},
        cookies=auth_cookies,
    )

    assert response.status_code == 404
    assert response.json() == {"message": "Variable not found"}


def test_update_variable_without_admin_session_returns_401(client, environment, auth_cookies, master_key_configured):
    created = _create_variable(client, auth_cookies, environment)

    response = client.put(
        f"/admin/api/variables/{created['id']}",
        json={"value": "9090", "secret_flag": False},
    )

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


# --- delete ---------------------------------------------------------------


def test_delete_variable_removes_it(client, db_session, environment, auth_cookies, master_key_configured):
    created = _create_variable(client, auth_cookies, environment)

    response = client.delete(f"/admin/api/variables/{created['id']}", cookies=auth_cookies)

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert db_session.get(Variable, created["id"]) is None


def test_delete_variable_records_success_audit_log_entry(
    client, db_session, environment, auth_cookies, master_key_configured
):
    created = _create_variable(client, auth_cookies, environment)
    db_session.query(AuditLog).delete()
    db_session.commit()

    client.delete(f"/admin/api/variables/{created['id']}", cookies=auth_cookies)

    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor == "alice"
    assert row.action == "variable.delete"
    assert row.resource_type == "variable"
    assert row.resource_id == created["id"]
    assert row.outcome == "success"


def test_delete_nonexistent_variable_returns_404(client, auth_cookies):
    response = client.delete("/admin/api/variables/does-not-exist", cookies=auth_cookies)

    assert response.status_code == 404
    assert response.json() == {"message": "Variable not found"}


def test_delete_variable_without_admin_session_returns_401(client, environment, auth_cookies, master_key_configured):
    created = _create_variable(client, auth_cookies, environment)

    response = client.delete(f"/admin/api/variables/{created['id']}")

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


# --- list ---------------------------------------------------------------


def test_list_variables_masks_secret_values(client, environment, auth_cookies, master_key_configured):
    _create_variable(client, auth_cookies, environment, key="PORT", value="8080", secret_flag=False)
    _create_variable(client, auth_cookies, environment, key="API_KEY", value="super-secret", secret_flag=True)

    response = client.get(f"/admin/api/environments/{environment.id}/variables", cookies=auth_cookies)

    assert response.status_code == 200
    body = response.json()
    by_key = {item["key"]: item for item in body}

    assert by_key["PORT"] == {"id": by_key["PORT"]["id"], "key": "PORT", "secret_flag": False, "value": "8080"}
    assert by_key["API_KEY"]["secret_flag"] is True
    assert by_key["API_KEY"]["value"] is None
    # Never leak the encrypted content either.
    assert "super-secret" not in response.text


def test_list_variables_scoped_to_requested_environment_only(
    client, environment, other_environment, auth_cookies, master_key_configured
):
    _create_variable(client, auth_cookies, environment, key="A", value="1")
    _create_variable(client, auth_cookies, other_environment, key="B", value="2")

    response = client.get(f"/admin/api/environments/{environment.id}/variables", cookies=auth_cookies)

    assert response.status_code == 200
    assert [item["key"] for item in response.json()] == ["A"]


def test_list_variables_under_nonexistent_environment_returns_404(client, auth_cookies):
    response = client.get("/admin/api/environments/does-not-exist/variables", cookies=auth_cookies)

    assert response.status_code == 404
    assert response.json() == {"message": "Environment not found"}


def test_list_variables_without_admin_session_returns_401(client, environment):
    response = client.get(f"/admin/api/environments/{environment.id}/variables")

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


# --- reveal ---------------------------------------------------------------


def test_reveal_secret_variable_returns_decrypted_value(
    client, environment, auth_cookies, master_key_configured
):
    created = _create_variable(client, auth_cookies, environment, key="API_KEY", value="super-secret", secret_flag=True)

    response = client.post(f"/admin/api/variables/{created['id']}/reveal", cookies=auth_cookies)

    assert response.status_code == 200
    assert response.json() == {"value": "super-secret"}


def test_reveal_non_secret_variable_returns_plain_value(client, environment, auth_cookies, master_key_configured):
    created = _create_variable(client, auth_cookies, environment, key="PORT", value="8080", secret_flag=False)

    response = client.post(f"/admin/api/variables/{created['id']}/reveal", cookies=auth_cookies)

    assert response.status_code == 200
    assert response.json() == {"value": "8080"}


def test_reveal_secret_variable_records_success_audit_log_entry_without_secret_content(
    client, db_session, environment, auth_cookies, master_key_configured
):
    created = _create_variable(
        client, auth_cookies, environment, key="API_KEY", value="super-secret", secret_flag=True
    )
    db_session.query(AuditLog).delete()
    db_session.commit()

    client.post(f"/admin/api/variables/{created['id']}/reveal", cookies=auth_cookies)

    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor == "alice"
    assert row.action == "variable.reveal"
    assert row.resource_type == "variable"
    assert row.resource_id == created["id"]
    assert row.outcome == "success"
    assert "super-secret" not in row.reason
    assert "super-secret" not in row.resource_id


def test_reveal_secret_variable_without_master_key_returns_503(
    client, environment, auth_cookies, master_key_configured
):
    created = _create_variable(client, auth_cookies, environment, key="API_KEY", value="super-secret", secret_flag=True)

    get_settings.cache_clear()
    import os

    old = os.environ.pop("MASTER_KEY", None)
    try:
        get_settings.cache_clear()
        response = client.post(f"/admin/api/variables/{created['id']}/reveal", cookies=auth_cookies)
    finally:
        if old is not None:
            os.environ["MASTER_KEY"] = old
        get_settings.cache_clear()

    assert response.status_code == 503
    assert response.json() == {"message": "Master key is not configured"}


def test_reveal_nonexistent_variable_returns_404(client, auth_cookies):
    response = client.post("/admin/api/variables/does-not-exist/reveal", cookies=auth_cookies)

    assert response.status_code == 404
    assert response.json() == {"message": "Variable not found"}


def test_reveal_variable_without_admin_session_returns_401(client, environment, auth_cookies, master_key_configured):
    created = _create_variable(client, auth_cookies, environment, key="API_KEY", value="super-secret", secret_flag=True)

    response = client.post(f"/admin/api/variables/{created['id']}/reveal")

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}
