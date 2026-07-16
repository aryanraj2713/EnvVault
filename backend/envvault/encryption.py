"""Encryption_Service: Fernet-backed encrypt/decrypt for Secret_Variable values.

Wraps the `cryptography` package's `Fernet` symmetric encryption to satisfy
Req 4.1 (encrypt Secret_Variable values before persistence) and Req 4.3
(decrypt them again when a caller is authorized to see the Plaintext_Value).

Two failure modes are translated into dedicated exceptions so callers (API
routers) never see raw `cryptography` exceptions or leak sensitive detail:

- `MasterKeyNotConfigured`: raised when `encrypt`/`decrypt` is invoked while
  no Master_Key is configured (Req 4.6, 15.1/15.2). This is distinct from an
  invalid-format Master_Key, which is validated once at startup (task 1.3).
- `DecryptionFailed`: raised when Fernet's `InvalidToken` is caught during
  decryption (e.g. wrong or rotated Master_Key). The original exception and
  the ciphertext are never included in the message (Req 4.7, 15.4).

Per Req 15.5, the Master_Key itself is never logged or included in any
exception message raised by this module.
"""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken


class MasterKeyNotConfigured(Exception):
    """Raised when an encrypt/decrypt operation is attempted without a
    configured Master_Key.

    Requirements: 4.6, 15.1, 15.2
    """

    def __init__(self) -> None:
        super().__init__("Master key is not configured")


class DecryptionFailed(Exception):
    """Raised when a Secret_Variable's Encrypted_Value cannot be decrypted
    with the configured Master_Key.

    Deliberately generic: never includes the ciphertext or the underlying
    `cryptography` exception's message, so no internal detail is exposed to
    callers or logs.

    Requirements: 4.7, 15.4
    """

    def __init__(self) -> None:
        super().__init__("Unable to decrypt value")


class EncryptionService:
    """Stateless-from-the-caller's-perspective wrapper around Fernet.

    Instantiated once from the configured Master_Key (e.g.
    `EncryptionService(settings.master_key)`). The underlying `Fernet`
    instance is constructed lazily and cached on first use rather than at
    `__init__` time, since the Master_Key may be absent (Req 4.5 permits
    startup without one) and construction should only fail when an
    operation is actually attempted (Req 4.6).
    """

    def __init__(self, master_key: str | None) -> None:
        self._master_key = master_key
        self._fernet: Fernet | None = None

    def _get_fernet(self) -> Fernet:
        if self._master_key is None:
            raise MasterKeyNotConfigured()
        if self._fernet is None:
            self._fernet = Fernet(self._master_key)
        return self._fernet

    def encrypt(self, plaintext: str) -> str:
        """Encrypt `plaintext` and return a url-safe ciphertext string.

        Raises `MasterKeyNotConfigured` if no Master_Key is configured.

        Requirements: 4.1, 4.3
        """

        fernet = self._get_fernet()
        return fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, ciphertext: str) -> str:
        """Decrypt `ciphertext` and return the original plaintext string.

        Raises `MasterKeyNotConfigured` if no Master_Key is configured, or
        `DecryptionFailed` if the ciphertext cannot be decrypted with the
        configured Master_Key (never exposing the ciphertext or the
        underlying exception detail).

        Requirements: 4.3, 4.7, 15.4
        """

        fernet = self._get_fernet()
        try:
            plaintext = fernet.decrypt(ciphertext.encode("ascii"))
        except InvalidToken:
            raise DecryptionFailed() from None
        return plaintext.decode("utf-8")
