"""Master_Key startup validation.

The Master_Key is supplied exclusively via the `MASTER_KEY` server-side
environment variable (Req 15.1) and must be a 32-byte, url-safe
base64-encoded value usable to construct a `cryptography.fernet.Fernet`
instance.

This module implements only the startup validation gate described in
Req 4.5/15.2/15.3:

- Absent Master_Key: startup proceeds, a configuration warning is logged.
- Present but malformed Master_Key: startup aborts (non-zero exit) before
  Uvicorn accepts connections.
- Present and valid Master_Key: startup proceeds silently.

The actual encrypt/decrypt Encryption_Service (Req 4.1-4.3, 4.6-4.9) is
implemented separately (task 4.1); `is_valid_fernet_key` is exposed here so
that later task can reuse the same validation logic without duplicating it.
"""

from __future__ import annotations

import logging

from cryptography.fernet import Fernet

from envvault.config import Settings

logger = logging.getLogger("envvault.master_key")


class MasterKeyInvalidError(Exception):
    """Raised when a configured Master_Key fails Fernet format validation.

    Intended to be raised during application startup, before Uvicorn
    begins accepting connections, and to cause the process to exit
    non-zero (Req 15.3).
    """


def is_valid_fernet_key(key: str) -> bool:
    """Return whether ``key`` can construct a valid `Fernet` instance.

    A valid Fernet key is a 32-byte value, url-safe base64 encoded. This
    never logs or returns the key value itself (Req 15.5).
    """

    try:
        Fernet(key)
    except (ValueError, TypeError):
        return False
    return True


def validate_master_key_at_startup(settings: Settings) -> None:
    """Validate ``settings.master_key`` before the app accepts requests.

    - If the Master_Key is absent, logs a configuration warning and
      returns, permitting startup to proceed (Req 4.5, 15.2).
    - If the Master_Key is present but malformed, raises
      ``MasterKeyInvalidError`` so the caller can abort startup with a
      non-zero exit before Uvicorn accepts connections (Req 15.3). The
      raised error message never includes the Master_Key value (Req 15.5).
    - If the Master_Key is present and valid, returns without logging.
    """

    if settings.master_key is None:
        logger.warning(
            "MASTER_KEY is not configured; startup will proceed, but any "
            "operation requiring Secret_Variable encryption or decryption "
            "will be rejected until a valid MASTER_KEY is set."
        )
        return

    if not is_valid_fernet_key(settings.master_key):
        raise MasterKeyInvalidError(
            "MASTER_KEY is configured but is not a valid Fernet key "
            "(expected a 32-byte, url-safe base64-encoded value)."
        )
