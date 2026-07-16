"""Admin_Credential creation and password hashing.

Implements Req 6.3 ("THE Database SHALL store the Admin_Credential as a
salted hash and SHALL NOT store the Admin_User's plaintext password") by
routing every password through Argon2 (`argon2-cffi`) before it ever
touches the ORM/Database, and by never returning or logging the
plaintext password after hashing.

- `hash_password`: produces a salted Argon2 hash string. Argon2 generates
  a fresh random salt per call, so hashing the same password twice
  yields two different hash strings.
- `verify_password`: verifies a plaintext candidate against a stored
  hash. Returns `False` (rather than raising) both for a genuine
  mismatch and for a malformed/corrupt hash string, so callers never
  need to catch argon2 exceptions themselves.
- `create_admin_credential`: hashes `password` and persists a new
  `AdminCredential` row whose only password-related field is
  `password_hash`; the plaintext `password` argument is discarded once
  hashing completes and is never stored, logged, or returned.
"""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from sqlalchemy.orm import Session

from envvault.models import AdminCredential

_hasher = PasswordHasher()


def hash_password(plaintext: str) -> str:
    """Hash `plaintext` and return a salted Argon2 hash string.

    Requirements: 6.3
    """

    return _hasher.hash(plaintext)


def verify_password(plaintext: str, password_hash: str) -> bool:
    """Verify `plaintext` against `password_hash`.

    Returns `True` only if `plaintext` matches the hash. Returns `False`
    (never raises) both for a genuine mismatch and for a malformed or
    corrupt `password_hash` value, so callers can treat any non-`True`
    result uniformly as "not authenticated".

    Requirements: 6.3
    """

    try:
        return _hasher.verify(password_hash, plaintext)
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


def create_admin_credential(db_session: Session, username: str, password: str) -> AdminCredential:
    """Create and persist a new `AdminCredential` for `username`.

    Only `hash_password(password)` is ever written to the row's
    `password_hash` column; the `password` argument itself is never
    stored, logged, or returned by this function.

    Requirements: 6.3
    """

    credential = AdminCredential(username=username, password_hash=hash_password(password))
    db_session.add(credential)
    db_session.commit()
    return credential
