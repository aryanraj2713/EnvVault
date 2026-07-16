"""Admin_Session issuance and invalidation.

Implements the session-issuance half of Req 6.1 (login establishes an
Admin_Session) and Req 6.5 (logout invalidates it): the opaque session id
handed to the client is a cryptographically random value generated with
`secrets.token_urlsafe`; only its SHA-256 hash is ever persisted, so a
Database compromise alone cannot yield a usable session id (mirrors the
Admin_Credential/API_Token hashing pattern elsewhere in the codebase).

- `generate_session_id` / `hash_session_id`: the raw<->hash pair. The raw
  value is returned to the caller exactly once, at creation
  (`create_admin_session`), and is never stored, logged, or returned again.
- `create_admin_session`: persists a new `AdminSession` row and returns
  both the ORM row and the one-time raw session id.
- `invalidate_session`: looks up an `AdminSession` by the hash of a raw
  session id and marks it `revoked_at` if found and not already revoked.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from envvault.models import AdminSession


def generate_session_id() -> str:
    """Generate a cryptographically random, URL-safe opaque session id."""

    return secrets.token_urlsafe(32)


def hash_session_id(session_id: str) -> str:
    """Return the SHA-256 hex digest of `session_id`, for storage/lookup."""

    return hashlib.sha256(session_id.encode("utf-8")).hexdigest()


def create_admin_session(db_session: Session, admin_credential_id: str) -> tuple[AdminSession, str]:
    """Create and persist a new `AdminSession` for `admin_credential_id`.

    Returns the persisted ORM row *and* the one-time raw opaque session id.
    Only `hash_session_id(raw_session_id)` is ever written to the row's
    `session_id_hash` column; the raw value itself is never stored, logged,
    or returned again after this call.

    Requirements: 6.1
    """

    raw_session_id = generate_session_id()
    session_row = AdminSession(
        admin_credential_id=admin_credential_id,
        session_id_hash=hash_session_id(raw_session_id),
    )
    db_session.add(session_row)
    db_session.commit()
    return session_row, raw_session_id


def invalidate_session(db_session: Session, session_id: str) -> bool:
    """Invalidate the `AdminSession` matching raw `session_id`, if any.

    Hashes `session_id` and looks up the matching row; if found and not
    already revoked, sets `revoked_at` to the current UTC time and commits.

    Returns whether a not-yet-revoked session was found and invalidated
    (`False` if no session matches the hash, or if it was already revoked
    or never existed).

    Requirements: 6.5
    """

    session_hash = hash_session_id(session_id)
    session_row = db_session.scalar(
        select(AdminSession).where(AdminSession.session_id_hash == session_hash)
    )
    if session_row is None or session_row.revoked_at is not None:
        return False

    session_row.revoked_at = datetime.now(timezone.utc)
    db_session.commit()
    return True
