"""Unit tests for the External_API `require_api_token` auth dependency.

Validates: Requirements 5.2, 5.3, 5.4, 5.9
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from envvault.api_auth import require_api_token
from envvault.api_tokens import generate_api_token, hash_api_token, token_display_prefix
from envvault.db import get_db_session
from envvault.models import APIToken, AuditLog, Base, Environment, Project

# A small test-only protected route used to exercise `require_api_token`
# through a real FastAPI request/response cycle, using the same
# `{project}`/`{environment}` path parameter names every real
# External_API route (task 14.4) will use. Registers the same
# `HTTPException.detail`-as-body exception handler as `envvault.main` so
# the response shape matches what real External_API routes return.
_test_app = FastAPI()


@_test_app.exception_handler(HTTPException)
async def _http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    body = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)


@_test_app.get("/test-scope/{project}/{environment}")
def _protected_route(environment: Environment = Depends(require_api_token)) -> dict[str, str]:
    return {"environment_id": environment.id}


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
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

    _test_app.dependency_overrides[get_db_session] = _override_get_db_session
    try:
        yield TestClient(_test_app)
    finally:
        _test_app.dependency_overrides.pop(get_db_session, None)


def _create_project(db_session: Session, name: str = "proj") -> Project:
    project = Project(name=name, name_normalized=name.lower())
    db_session.add(project)
    db_session.commit()
    return project


def _create_environment(db_session: Session, project: Project, name: str = "dev") -> Environment:
    environment = Environment(project_id=project.id, name=name, name_normalized=name.lower())
    db_session.add(environment)
    db_session.commit()
    return environment


def _create_token(
    db_session: Session,
    project: Project,
    environment: Environment | None = None,
    revoked: bool = False,
) -> str:
    """Create a persisted APIToken and return its raw (pre-hash) value."""

    raw_token = generate_api_token()
    db_session.add(
        APIToken(
            project_id=project.id,
            environment_id=environment.id if environment else None,
            token_hash=hash_api_token(raw_token),
            token_prefix=token_display_prefix(raw_token),
            revoked_at=datetime.now(timezone.utc) if revoked else None,
        )
    )
    db_session.commit()
    return raw_token


def _get(client: TestClient, project: str, environment: str, token: str | None = None):
    headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
    return client.get(f"/test-scope/{project}/{environment}", headers=headers)


def test_missing_authorization_header_returns_401(client):
    response = client.get("/test-scope/proj/dev")

    assert response.status_code == 401


def test_malformed_token_records_unauthorized_audit_log_entry(client, db_session):
    response = _get(client, "proj", "dev", "not-even-close")

    assert response.status_code == 401
    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.outcome == "unauthorized"
    assert row.resource_type == "external_api"
    assert row.resource_id == "proj/dev"
    assert row.reason == "missing_or_malformed_token"


def test_wellformed_but_nonexistent_token_records_forbidden_audit_log_entry(client, db_session):
    project = _create_project(db_session)
    _create_environment(db_session, project)
    fake_but_wellformed_token = generate_api_token()

    response = _get(client, "proj", "dev", fake_but_wellformed_token)

    assert response.status_code == 403
    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.outcome == "forbidden"
    assert row.resource_type == "external_api"
    assert row.resource_id == "proj/dev"


def test_revoked_token_records_unauthorized_audit_log_entry(client, db_session):
    project = _create_project(db_session)
    environment = _create_environment(db_session, project)
    raw_token = _create_token(db_session, project, environment, revoked=True)

    response = _get(client, "proj", "dev", raw_token)

    assert response.status_code == 401
    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    assert rows[0].outcome == "unauthorized"
    assert rows[0].reason == "revoked_token"


@pytest.mark.parametrize(
    "bad_token",
    [
        "not-even-close",
        "evt_tooshort",
        "wrongprefix_" + "a" * 43,
        "evt_" + "a" * 42,  # one char short
        "evt_" + "a" * 44,  # one char long
        "evt_" + ("!" * 43),  # invalid characters
    ],
)
def test_malformed_token_returns_401_without_any_db_rows(client, bad_token):
    # No Project/Environment/APIToken rows exist at all; a malformed
    # token must 401 before any DB lookup is attempted (Req 5.2).
    response = _get(client, "proj", "dev", bad_token)

    assert response.status_code == 401


def test_wellformed_but_nonexistent_token_returns_403_not_401(client, db_session):
    project = _create_project(db_session)
    _create_environment(db_session, project)
    fake_but_wellformed_token = generate_api_token()

    response = _get(client, "proj", "dev", fake_but_wellformed_token)

    assert response.status_code == 403


def test_revoked_token_returns_401(client, db_session):
    project = _create_project(db_session)
    environment = _create_environment(db_session, project)
    raw_token = _create_token(db_session, project, environment, revoked=True)

    response = _get(client, "proj", "dev", raw_token)

    assert response.status_code == 401


def test_token_scoped_to_different_project_returns_403(client, db_session):
    project_a = _create_project(db_session, "proj-a")
    _create_environment(db_session, project_a, "dev")
    project_b = _create_project(db_session, "proj-b")
    environment_b = _create_environment(db_session, project_b, "dev")
    raw_token = _create_token(db_session, project_b, environment_b)

    response = _get(client, "proj-a", "dev", raw_token)

    assert response.status_code == 403


def test_environment_specific_token_scoped_to_different_environment_returns_403(client, db_session):
    project = _create_project(db_session)
    dev = _create_environment(db_session, project, "dev")
    _create_environment(db_session, project, "prod")
    raw_token = _create_token(db_session, project, dev)

    response = _get(client, "proj", "prod", raw_token)

    assert response.status_code == 403


def test_project_wide_token_succeeds_for_any_environment_in_project(client, db_session):
    project = _create_project(db_session)
    _create_environment(db_session, project, "dev")
    _create_environment(db_session, project, "prod")
    raw_token = _create_token(db_session, project, environment=None)

    dev_response = _get(client, "proj", "dev", raw_token)
    prod_response = _get(client, "proj", "prod", raw_token)

    assert dev_response.status_code == 200
    assert prod_response.status_code == 200


def test_environment_specific_token_succeeds_only_for_that_environment(client, db_session):
    project = _create_project(db_session)
    dev = _create_environment(db_session, project, "dev")
    _create_environment(db_session, project, "prod")
    raw_token = _create_token(db_session, project, dev)

    dev_response = _get(client, "proj", "dev", raw_token)
    prod_response = _get(client, "proj", "prod", raw_token)

    assert dev_response.status_code == 200
    assert dev_response.json() == {"environment_id": dev.id}
    assert prod_response.status_code == 403


def test_nonexistent_project_name_returns_403_not_404(client, db_session):
    project = _create_project(db_session)
    environment = _create_environment(db_session, project)
    raw_token = _create_token(db_session, project, environment)

    response = _get(client, "no-such-project", "dev", raw_token)

    assert response.status_code == 403


def test_nonexistent_environment_name_returns_403_not_404(client, db_session):
    project = _create_project(db_session)
    environment = _create_environment(db_session, project)
    raw_token = _create_token(db_session, project, environment)

    response = _get(client, "proj", "no-such-environment", raw_token)

    assert response.status_code == 403


def test_revoked_and_out_of_scope_token_returns_401_revocation_takes_precedence(client, db_session):
    project_a = _create_project(db_session, "proj-a")
    _create_environment(db_session, project_a, "dev")
    project_b = _create_project(db_session, "proj-b")
    environment_b = _create_environment(db_session, project_b, "dev")
    # Scoped to project_b, so requesting project_a is out-of-scope (403);
    # also revoked, so revocation (401) must win per Req 5.9.
    raw_token = _create_token(db_session, project_b, environment_b, revoked=True)

    response = _get(client, "proj-a", "dev", raw_token)

    assert response.status_code == 401
