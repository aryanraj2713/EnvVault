"""Unit tests for Master_Key startup validation (envvault.master_key).

Validates: Requirements 4.5, 15.2, 15.3
"""

from __future__ import annotations

import logging

import pytest
from cryptography.fernet import Fernet

from envvault.config import Settings
from envvault.master_key import (
    MasterKeyInvalidError,
    is_valid_fernet_key,
    validate_master_key_at_startup,
)


def test_absent_master_key_logs_warning_and_does_not_raise(
    caplog: pytest.LogCaptureFixture,
):
    settings = Settings(master_key=None)

    with caplog.at_level(logging.WARNING, logger="envvault.master_key"):
        validate_master_key_at_startup(settings)

    assert any(
        "MASTER_KEY" in record.message for record in caplog.records
    )


def test_malformed_master_key_raises_without_leaking_key_value():
    bad_key = "this-is-not-a-valid-fernet-key"
    settings = Settings(master_key=bad_key)

    with pytest.raises(MasterKeyInvalidError) as exc_info:
        validate_master_key_at_startup(settings)

    assert bad_key not in str(exc_info.value)


def test_wrong_length_master_key_raises():
    settings = Settings(master_key="dG9vc2hvcnQ=")  # valid base64, wrong length

    with pytest.raises(MasterKeyInvalidError):
        validate_master_key_at_startup(settings)


def test_valid_master_key_passes_without_warning(caplog: pytest.LogCaptureFixture):
    valid_key = Fernet.generate_key().decode()
    settings = Settings(master_key=valid_key)

    with caplog.at_level(logging.WARNING, logger="envvault.master_key"):
        validate_master_key_at_startup(settings)

    assert caplog.records == []


def test_is_valid_fernet_key_true_for_generated_key():
    assert is_valid_fernet_key(Fernet.generate_key().decode()) is True


def test_is_valid_fernet_key_false_for_garbage_string():
    assert is_valid_fernet_key("not-a-key") is False


def test_is_valid_fernet_key_false_for_empty_string():
    assert is_valid_fernet_key("") is False
