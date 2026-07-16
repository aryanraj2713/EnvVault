"""Unit tests for the Admin_API auth router (envvault.routers.auth).

Validates: Requirements 6.1, 6.2, 6.5
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from envvault.admin_credentials import create_admin_credential
from envvault.admin_sessions import hash_session_id
from envvault.db import get_db_session
from envvault.main import app
from envvault.models import AdminSession, AuditLog, Base
from envvault.routers.auth import SESSION_COOKIE_NAME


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

    app.dependency_overrides[get_db_session] = _override_get_db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_login_with_correct_credentials_returns_ok_and_sets_session_cookie(client, db_session):
    create_admin_credential(db_session, "alice", "correct-horse-battery-staple")

    response = client.post(
        "/admin/api/auth/login",
        json={"username": "alice", "password": "correct-horse-battery-staple"},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert SESSION_COOKIE_NAME in response.cookies

    # The raw cookie value is never returned in the body, and the
    # persisted session hash never matches the raw cookie value directly.
    raw_session_id = response.cookies[SESSION_COOKIE_NAME]
    session_row = db_session.query(AdminSession).one()
    assert session_row.session_id_hash == hash_session_id(raw_session_id)
    assert session_row.revoked_at is None


def test_login_success_records_audit_log_entry(client, db_session):
    admin_credential = create_admin_credential(db_session, "alice", "correct-horse-battery-staple")

    response = client.post(
        "/admin/api/auth/login",
        json={"username": "alice", "password": "correct-horse-battery-staple"},
    )

    assert response.status_code == 200
    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor == "alice"
    assert row.action == "admin.login"
    assert row.resource_type == "admin_credential"
    assert row.resource_id == admin_credential.id
    assert row.outcome == "success"


def test_login_with_wrong_password_returns_generic_invalid_credentials_error(client, db_session):
    create_admin_credential(db_session, "alice", "correct-horse-battery-staple")

    response = client.post(
        "/admin/api/auth/login",
        json={"username": "alice", "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert response.json() == {"message": "Invalid credentials"}
    assert SESSION_COOKIE_NAME not in response.cookies


def test_login_with_nonexistent_username_returns_identical_error(client, db_session):
    create_admin_credential(db_session, "alice", "correct-horse-battery-staple")

    response = client.post(
        "/admin/api/auth/login",
        json={"username": "no-such-user", "password": "anything"},
    )

    assert response.status_code == 401
    assert response.json() == {"message": "Invalid credentials"}


def test_login_with_malformed_body_returns_identical_error(client):
    response = client.post("/admin/api/auth/login", json={"username": "alice"})

    assert response.status_code == 401
    assert response.json() == {"message": "Invalid credentials"}


def test_login_failure_responses_are_identical_across_failure_modes(client, db_session):
    create_admin_credential(db_session, "alice", "correct-horse-battery-staple")

    wrong_password_response = client.post(
        "/admin/api/auth/login", json={"username": "alice", "password": "wrong"}
    )
    unknown_user_response = client.post(
        "/admin/api/auth/login", json={"username": "bob", "password": "wrong"}
    )
    malformed_response = client.post("/admin/api/auth/login", json={"username": "alice"})

    assert (
        wrong_password_response.status_code
        == unknown_user_response.status_code
        == malformed_response.status_code
        == 401
    )
    assert (
        wrong_password_response.json()
        == unknown_user_response.json()
        == malformed_response.json()
        == {"message": "Invalid credentials"}
    )


def test_logout_invalidates_session_and_returns_success(client, db_session):
    create_admin_credential(db_session, "alice", "correct-horse-battery-staple")
    login_response = client.post(
        "/admin/api/auth/login",
        json={"username": "alice", "password": "correct-horse-battery-staple"},
    )
    assert login_response.status_code == 200

    logout_response = client.post("/admin/api/auth/logout")

    assert logout_response.status_code == 200
    session_row = db_session.query(AdminSession).one()
    assert session_row.revoked_at is not None


def test_logout_without_session_cookie_still_returns_success(client):
    response = client.post("/admin/api/auth/logout")

    assert response.status_code == 200


def test_logout_records_success_audit_log_entry(client, db_session):
    admin_credential = create_admin_credential(db_session, "alice", "correct-horse-battery-staple")
    login_response = client.post(
        "/admin/api/auth/login",
        json={"username": "alice", "password": "correct-horse-battery-staple"},
    )
    assert login_response.status_code == 200
    db_session.query(AuditLog).delete()
    db_session.commit()

    logout_response = client.post("/admin/api/auth/logout")

    assert logout_response.status_code == 200
    rows = db_session.query(AuditLog).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.actor == "alice"
    assert row.action == "admin.logout"
    assert row.resource_type == "admin_credential"
    assert row.resource_id == admin_credential.id
    assert row.outcome == "success"


def test_logout_without_live_session_does_not_record_audit_log_entry(client, db_session):
    response = client.post("/admin/api/auth/logout")

    assert response.status_code == 200
    assert db_session.query(AuditLog).count() == 0
