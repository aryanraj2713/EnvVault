"""Unit tests for the Encryption_Service (envvault.encryption).

Validates: Requirements 4.1, 4.3, 4.6, 4.7, 15.4, 15.5
"""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from envvault.encryption import (
    DecryptionFailed,
    EncryptionService,
    MasterKeyNotConfigured,
)

VALID_KEY = Fernet.generate_key().decode("ascii")
OTHER_KEY = Fernet.generate_key().decode("ascii")


@pytest.mark.parametrize(
    "plaintext",
    [
        "",
        "hello world",
        "a" * 10_000,
        "unicode: caf\u00e9 \u00f6\u00e4\u00fc \U0001f512",
        "line1\nline2\ttabbed",
    ],
)
def test_encrypt_then_decrypt_round_trips(plaintext: str):
    service = EncryptionService(VALID_KEY)

    ciphertext = service.encrypt(plaintext)
    result = service.decrypt(ciphertext)

    assert result == plaintext


def test_encrypt_produces_different_ciphertext_than_plaintext():
    service = EncryptionService(VALID_KEY)

    ciphertext = service.encrypt("super-secret-value")

    assert ciphertext != "super-secret-value"


def test_decrypt_with_wrong_master_key_raises_decryption_failed():
    encryptor = EncryptionService(VALID_KEY)
    decryptor = EncryptionService(OTHER_KEY)

    ciphertext = encryptor.encrypt("super-secret-value")

    with pytest.raises(DecryptionFailed):
        decryptor.decrypt(ciphertext)


def test_decrypt_failure_message_does_not_contain_ciphertext_or_master_key():
    encryptor = EncryptionService(VALID_KEY)
    decryptor = EncryptionService(OTHER_KEY)

    ciphertext = encryptor.encrypt("super-secret-value")

    with pytest.raises(DecryptionFailed) as exc_info:
        decryptor.decrypt(ciphertext)

    message = str(exc_info.value)
    assert ciphertext not in message
    assert VALID_KEY not in message
    assert OTHER_KEY not in message
    assert message == "Unable to decrypt value"
    # No chained/original cryptography exception should be exposed either.
    assert exc_info.value.__cause__ is None


def test_decrypt_with_malformed_ciphertext_raises_decryption_failed():
    service = EncryptionService(VALID_KEY)

    with pytest.raises(DecryptionFailed):
        service.decrypt("not-a-valid-fernet-token")


def test_encrypt_without_master_key_raises_master_key_not_configured():
    service = EncryptionService(None)

    with pytest.raises(MasterKeyNotConfigured):
        service.encrypt("value")


def test_decrypt_without_master_key_raises_master_key_not_configured():
    service = EncryptionService(None)

    with pytest.raises(MasterKeyNotConfigured):
        service.decrypt("ZmFrZS1jaXBoZXJ0ZXh0")


def test_master_key_not_configured_message_does_not_contain_master_key():
    service = EncryptionService(None)

    with pytest.raises(MasterKeyNotConfigured) as exc_info:
        service.encrypt("value")

    assert str(exc_info.value) == "Master key is not configured"


def test_fernet_instance_is_cached_across_calls():
    service = EncryptionService(VALID_KEY)

    service.encrypt("first")
    fernet_after_first_call = service._fernet
    service.encrypt("second")

    assert service._fernet is fernet_after_first_call
