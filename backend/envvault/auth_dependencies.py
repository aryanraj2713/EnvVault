"""Admin_API auth dependency (`require_admin`).

Implements design.md's "Admin_API auth (`require_admin`)" section: guards
every Admin_API route by accepting either a valid `envvault_session` cookie
or an `Authorization: Bearer <admin_token>` header, returning the
authenticated `AdminCredential` on success.

Check order (either being valid is sufficient, per Req 6.4):

1. Session path: hash the `envvault_session` cookie value and look up the
   matching `AdminSession` row. Valid only if `revoked_at IS NULL` and
   `now < last_authenticated_at + ADMIN_SESSION_TTL_SECONDS` (default 24h,
   Req 6.6).
2. Admin_Token path: hash the bearer token and look up the matching
   `AdminToken` row. Valid if `revoked_at IS NULL` (Admin_Token has no
   expiry column, only revocation).

If neither credential is present/valid, raises the single fixed 401
`{"message": "Authentication required"}` error (Req 6.4), distinct from
the login endpoint's `"Invalid credentials"` message.

Admin_Token *issuance* (generating/hashing a new raw token) is out of
scope for this module — only validation of an already-issued token's hash
is implemented here, via the local `hash_admin_token` helper (mirrors
`envvault.admin_sessions.hash_session_id`'s SHA-256 pattern).
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from envvault.admin_sessions import hash_session_id
from envvault.audit import AuditLogger
from envvault.config import get_settings
from envvault.db import get_db_session
from envvault.models import AdminCredential, AdminSession, AdminToken
from envvault.routers.auth import SESSION_COOKIE_NAME

#: Single fixed error for a missing/invalid/expired session or token, per
#: Req 6.4 and design.md's Error Handling section. Distinct from the login
#: endpoint's `"Invalid credentials"` message.
_AUTHENTICATION_REQUIRED_ERROR = HTTPException(
    status_code=401, detail={"message": "Authentication required"}
)

#: There is no authenticated identity yet when `require_admin` itself
#: rejects a request, so audit entries for this rejection use a fixed
#: placeholder actor (Req 14.4).
_ANONYMOUS_ACTOR = "anonymous"

_audit_logger = AuditLogger()


def hash_admin_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of `raw_token`, for storage/lookup.

    Mirrors `envvault.admin_sessions.hash_session_id`'s hashing pattern;
    Admin_Token issuance (generating a raw token and persisting this hash)
    is implemented elsewhere/later, this dependency only validates an
    already-issued token's hash.
    """

    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _authenticate_via_session(db_session: Session, raw_session_id: str) -> AdminCredential | None:
    """Return the `AdminCredential` for a valid, unexpired session, or None."""

    session_row = db_session.scalar(
        select(AdminSession).where(AdminSession.session_id_hash == hash_session_id(raw_session_id))
    )
    if session_row is None or session_row.revoked_at is not None:
        return None

    settings = get_settings()
    last_authenticated_at = session_row.last_authenticated_at
    if last_authenticated_at.tzinfo is None:
        # Some backends (e.g. SQLite) round-trip naive datetimes even
        # though the column is written with UTC-aware values; treat a
        # naive value as UTC rather than raising on comparison.
        last_authenticated_at = last_authenticated_at.replace(tzinfo=timezone.utc)
    expiry = last_authenticated_at + timedelta(seconds=settings.admin_session_ttl_seconds)
    if datetime.now(timezone.utc) >= expiry:
        return None

    return db_session.get(AdminCredential, session_row.admin_credential_id)


def _authenticate_via_token(db_session: Session, raw_token: str) -> AdminCredential | None:
    """Return the `AdminCredential` for a valid, unrevoked Admin_Token, or None."""

    token_row = db_session.scalar(
        select(AdminToken).where(AdminToken.token_hash == hash_admin_token(raw_token))
    )
    if token_row is None or token_row.revoked_at is not None:
        return None

    return db_session.get(AdminCredential, token_row.admin_credential_id)


def _extract_bearer_token(request: Request) -> str | None:
    """Return the raw token from an `Authorization: Bearer <token>` header, if present."""

    header = request.headers.get("authorization")
    if not header:
        return None

    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None

    return token


def require_admin(
    request: Request,
    db_session: Session = Depends(get_db_session),
) -> AdminCredential:
    """FastAPI dependency guarding Admin_API routes.

    Accepts either a valid `envvault_session` cookie or a valid
    `Authorization: Bearer <admin_token>` header; either being valid is
    sufficient. Raises 401 `"Authentication required"` if neither
    credential is present and valid.

    Requirements: 6.4, 6.6
    """

    raw_session_id = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_session_id:
        admin_credential = _authenticate_via_session(db_session, raw_session_id)
        if admin_credential is not None:
            return admin_credential

    raw_token = _extract_bearer_token(request)
    if raw_token:
        admin_credential = _authenticate_via_token(db_session, raw_token)
        if admin_credential is not None:
            return admin_credential

    _audit_logger.record(
        db_session,
        actor=_ANONYMOUS_ACTOR,
        action="admin_api.access",
        resource_type="admin_api",
        resource_id=request.url.path,
        outcome="unauthorized",
        reason="missing_or_invalid_admin_session_or_token",
    )
    raise _AUTHENTICATION_REQUIRED_ERROR
