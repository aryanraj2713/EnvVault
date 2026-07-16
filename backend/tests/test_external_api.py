"""Unit tests for the External_API Variable retrieval endpoints
(envvault.routers.external_api).

Validates: Requirements 5.1, 5.5, 5.6, 5.7, 5.8
"""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from envvault.api_tokens import generate_api_token, hash_api_token, token_display_prefix
from envvault.config import get_settings
from envvault.db import get_db_session
from envvault.main import app
from envvault.models import APIToken, Base, Environment, Project, Variable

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


def _create_variable(
    db_session: Session,
    environment: Environment,
    key: str,
    value: str,
    secret_flag: bool,
    encryption_service=None,
) -> Variable:
    if secret_flag:
        variable = Variable(
            environment_id=environment.id,
            key=key,
            value_plaintext=None,
            value_encrypted=encryption_service.encrypt(value),
            secret_flag=True,
        )
    else:
        variable = Variable(
            environment_id=environment.id,
            key=key,
            value_plaintext=value,
            value_encrypted=None,
            secret_flag=False,
        )
    db_session.add(variable)
    db_session.commit()
    return variable


def _create_token(
    db_session: Session,
    project: Project,
    environment: Environment | None = None,
) -> str:
    raw_token = generate_api_token()
    db_session.add(
        APIToken(
            project_id=project.id,
            environment_id=environment.id if environment else None,
            token_hash=hash_api_token(raw_token),
            token_prefix=token_display_prefix(raw_token),
        )
    )
    db_session.commit()
    return raw_token


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# --- list -------------------------------------------------------------


def test_list_variables_returns_decrypted_values_for_mixed_secrets(
    client, db_session, project, environment, master_key_configured
):
    from envvault.encryption import EncryptionService

    encryption_service = EncryptionService(master_key_configured)
    _create_variable(db_session, environment, "PORT", "8080", secret_flag=False)
    _create_variable(
        db_session, environment, "API_KEY", "super-secret", secret_flag=True, encryption_service=encryption_service
    )
    raw_token = _create_token(db_session, project, environment)

    response = client.get(
        "/api/v1/projects/my-app/environments/dev/variables",
        headers=_auth_headers(raw_token),
    )

    assert response.status_code == 200
    by_key = {item["key"]: item for item in response.json()}
    assert by_key["PORT"] == {"key": "PORT", "value": "8080", "secret_flag": False}
    assert by_key["API_KEY"] == {"key": "API_KEY", "value": "super-secret", "secret_flag": True}


def test_list_variables_on_empty_environment_returns_empty_list(client, db_session, project, environment):
    raw_token = _create_token(db_session, project, environment)

    response = client.get(
        "/api/v1/projects/my-app/environments/dev/variables",
        headers=_auth_headers(raw_token),
    )

    assert response.status_code == 200
    assert response.json() == []


def test_list_variables_rejects_out_of_scope_token(client, db_session, project, environment):
    other = Project(name="other-app", name_normalized="other-app")
    db_session.add(other)
    db_session.commit()
    raw_token = _create_token(db_session, other)

    response = client.get(
        "/api/v1/projects/my-app/environments/dev/variables",
        headers=_auth_headers(raw_token),
    )

    assert response.status_code == 403


# --- single fetch -------------------------------------------------------


def test_get_variable_exact_case_sensitive_match_returns_decrypted_value(
    client, db_session, project, environment, master_key_configured
):
    from envvault.encryption import EncryptionService

    encryption_service = EncryptionService(master_key_configured)
    _create_variable(
        db_session, environment, "API_KEY", "super-secret", secret_flag=True, encryption_service=encryption_service
    )
    raw_token = _create_token(db_session, project, environment)

    response = client.get(
        "/api/v1/projects/my-app/environments/dev/variables/API_KEY",
        headers=_auth_headers(raw_token),
    )

    assert response.status_code == 200
    assert response.json() == {"key": "API_KEY", "value": "super-secret", "secret_flag": True}


def test_get_variable_with_differing_case_returns_404(client, db_session, project, environment):
    _create_variable(db_session, environment, "API_KEY", "super-secret", secret_flag=False)
    raw_token = _create_token(db_session, project, environment)

    response = client.get(
        "/api/v1/projects/my-app/environments/dev/variables/api_key",
        headers=_auth_headers(raw_token),
    )

    assert response.status_code == 404
    assert response.json() == {"message": "Variable not found"}


def test_get_nonexistent_variable_key_returns_404(client, db_session, project, environment):
    raw_token = _create_token(db_session, project, environment)

    response = client.get(
        "/api/v1/projects/my-app/environments/dev/variables/DOES_NOT_EXIST",
        headers=_auth_headers(raw_token),
    )

    assert response.status_code == 404
    assert response.json() == {"message": "Variable not found"}


def test_get_variable_rejects_out_of_scope_token(client, db_session, project, environment):
    other = Project(name="other-app", name_normalized="other-app")
    db_session.add(other)
    db_session.commit()
    _create_variable(db_session, environment, "PORT", "8080", secret_flag=False)
    raw_token = _create_token(db_session, other)

    response = client.get(
        "/api/v1/projects/my-app/environments/dev/variables/PORT",
        headers=_auth_headers(raw_token),
    )

    assert response.status_code == 403


# --- export -------------------------------------------------------------


def test_export_returns_dotenv_formatted_plain_text_with_secrets_decrypted(
    client, db_session, project, environment, master_key_configured
):
    from envvault.encryption import EncryptionService

    encryption_service = EncryptionService(master_key_configured)
    _create_variable(db_session, environment, "PORT", "8080", secret_flag=False)
    _create_variable(
        db_session, environment, "API_KEY", "super-secret", secret_flag=True, encryption_service=encryption_service
    )
    raw_token = _create_token(db_session, project, environment)

    response = client.get(
        "/api/v1/projects/my-app/environments/dev/export",
        headers=_auth_headers(raw_token),
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    lines = set(response.text.split("\n"))
    assert lines == {"PORT=8080", "API_KEY=super-secret"}


def test_export_on_empty_environment_returns_empty_body(client, db_session, project, environment):
    raw_token = _create_token(db_session, project, environment)

    response = client.get(
        "/api/v1/projects/my-app/environments/dev/export",
        headers=_auth_headers(raw_token),
    )

    assert response.status_code == 200
    assert response.text == ""
    assert response.headers["content-type"].startswith("text/plain")


def test_export_rejects_out_of_scope_token(client, db_session, project, environment):
    other = Project(name="other-app", name_normalized="other-app")
    db_session.add(other)
    db_session.commit()
    raw_token = _create_token(db_session, other)

    response = client.get(
        "/api/v1/projects/my-app/environments/dev/export",
        headers=_auth_headers(raw_token),
    )

    assert response.status_code == 403
