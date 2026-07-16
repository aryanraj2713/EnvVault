"""Unit tests for the Admin_API `require_admin` auth dependency.

Validates: Requirements 6.4, 6.6
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from envvault.admin_credentials import create_admin_credential
from envvault.admin_sessions import create_admin_session, hash_session_id
from envvault.auth_dependencies import hash_admin_token, require_admin
from envvault.db import get_db_session
from envvault.models import AdminCredential, AdminSession, AdminToken, AuditLog, Base
from envvault.routers.auth import SESSION_COOKIE_NAME

# A small test-only protected route used to exercise `require_admin`
# through a real FastAPI request/response cycle, mirroring how any real
# Admin_API route will depend on it. Registers the same
# `HTTPException.detail`-as-body exception handler as `envvault.main` so
# the response shape matches what real Admin_API routes return.
_test_app = FastAPI()


@_test_app.exception_handler(HTTPException)
async def _http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    body = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)


@_test_app.get("/protected")
def _protected_route(admin_credential: AdminCredential = Depends(require_admin)) -> dict[str, str]:
    return {"username": admin_credential.username}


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


def _create_admin(db_session: Session) -> AdminCredential:
    return create_admin_credential(db_session, "alice", "correct-horse-battery-staple")


def test_valid_unexpired_session_cookie_succeeds(client, db_session):
    admin = _create_admin(db_session)
    _session_row, raw_session_id = create_admin_session(db_session, admin.id)

    response = client.get("/protected", cookies={SESSION_COOKIE_NAME: raw_session_id})

    assert response.status_code == 200
    assert response.json() == {"username": "alice"}


def test_missing_credentials_returns_authentication_required(client):
    response = client.get("/protected")

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


def test_revoked_session_fails(client, db_session):
    admin = _create_admin(db_session)
    _session_row, raw_session_id = create_admin_session(db_session, admin.id)
    session_row = db_session.query(AdminSession).one()
    session_row.revoked_at = datetime.now(timezone.utc)
    db_session.commit()

    response = client.get("/protected", cookies={SESSION_COOKIE_NAME: raw_session_id})

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


def test_expired_session_fails(client, db_session):
    admin = _create_admin(db_session)
    _session_row, raw_session_id = create_admin_session(db_session, admin.id)
    session_row = db_session.query(AdminSession).one()
    session_row.last_authenticated_at = datetime.now(timezone.utc) - timedelta(days=2)
    db_session.commit()

    response = client.get("/protected", cookies={SESSION_COOKIE_NAME: raw_session_id})

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


def test_valid_unrevoked_admin_token_via_bearer_header_succeeds(client, db_session):
    admin = _create_admin(db_session)
    raw_token = "test-admin-token-value"
    db_session.add(AdminToken(admin_credential_id=admin.id, token_hash=hash_admin_token(raw_token)))
    db_session.commit()

    response = client.get("/protected", headers={"Authorization": f"Bearer {raw_token}"})

    assert response.status_code == 200
    assert response.json() == {"username": "alice"}


def test_revoked_admin_token_fails(client, db_session):
    admin = _create_admin(db_session)
    raw_token = "test-admin-token-value"
    db_session.add(
        AdminToken(
            admin_credential_id=admin.id,
            token_hash=hash_admin_token(raw_token),
            revoked_at=datetime.now(timezone.utc),
        )
    )
    db_session.commit()

    response = client.get("/protected", headers={"Authorization": f"Bearer {raw_token}"})

    assert response.status_code == 401
    assert response.json() == {"message": "Authentication required"}


def test_missing_credentials_records_unauthorized_audit_log_entry(client, db_session):
    response = client.get("/protected")

    assert response.status_code == 401
    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.outcome == "unauthorized"
    assert row.resource_type == "admin_api"
    assert row.resource_id == "/protected"
    assert row.action == "admin_api.access"


def test_invalid_cookie_with_valid_bearer_token_still_succeeds(client, db_session):
    admin = _create_admin(db_session)
    raw_token = "test-admin-token-value"
    db_session.add(AdminToken(admin_credential_id=admin.id, token_hash=hash_admin_token(raw_token)))
    db_session.commit()

    response = client.get(
        "/protected",
        cookies={SESSION_COOKIE_NAME: "not-a-real-session-id"},
        headers={"Authorization": f"Bearer {raw_token}"},
    )

    assert response.status_code == 200
    assert response.json() == {"username": "alice"}
