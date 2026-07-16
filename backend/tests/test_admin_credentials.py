"""Unit tests for Admin_Credential creation and password hashing
(envvault.admin_credentials).

Validates: Requirements 6.3
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from envvault.admin_credentials import (
    create_admin_credential,
    hash_password,
    verify_password,
)
from envvault.models import AdminCredential, Base


@pytest.fixture()
def session():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def test_hash_password_is_salted_and_differs_across_calls():
    first = hash_password("correct-horse-battery-staple")
    second = hash_password("correct-horse-battery-staple")

    assert first != second


def test_hash_password_does_not_return_plaintext():
    plaintext = "correct-horse-battery-staple"

    result = hash_password(plaintext)

    assert result != plaintext
    assert plaintext not in result


def test_verify_password_returns_true_for_correct_password():
    password_hash = hash_password("correct-horse-battery-staple")

    assert verify_password("correct-horse-battery-staple", password_hash) is True


def test_verify_password_returns_false_for_incorrect_password():
    password_hash = hash_password("correct-horse-battery-staple")

    assert verify_password("wrong-password", password_hash) is False


def test_verify_password_returns_false_for_malformed_hash():
    assert verify_password("any-password", "not-a-valid-argon2-hash") is False


def test_verify_password_returns_false_for_empty_hash():
    assert verify_password("any-password", "") is False


def test_create_admin_credential_persists_verifiable_hash(session):
    credential = create_admin_credential(session, "alice", "correct-horse-battery-staple")

    assert isinstance(credential, AdminCredential)
    assert credential.username == "alice"
    assert credential.password_hash != "correct-horse-battery-staple"
    assert verify_password("correct-horse-battery-staple", credential.password_hash) is True

    persisted = session.get(AdminCredential, credential.id)
    assert persisted is not None
    assert persisted.password_hash == credential.password_hash
    assert persisted.password_hash != "correct-horse-battery-staple"


def test_create_admin_credential_rejects_wrong_password_on_verify(session):
    credential = create_admin_credential(session, "bob", "correct-horse-battery-staple")

    assert verify_password("incorrect-password", credential.password_hash) is False
