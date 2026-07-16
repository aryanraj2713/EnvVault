"""Admin_API authentication endpoints: login and logout.

Implements:

- `POST /admin/api/auth/login` (Req 6.1, 6.2): validates username/password
  against `AdminCredential`. On success, issues an `AdminSession` and sets
  its one-time raw session id as an HttpOnly, SameSite=Lax cookie
  (`envvault_session`), never in the response body. On *any* failure —
  unknown username, wrong password, or a malformed request body — responds
  with the identical HTTP 401 `{"message": "Invalid credentials"}` body via
  a single shared exception path, so no response-shape or timing
  difference can reveal which sub-condition triggered the failure or
  whether the username exists.
- `POST /admin/api/auth/logout` (Req 6.5): invalidates the `AdminSession`
  matching the `envvault_session` cookie, if present, and clears the
  cookie. Always succeeds, including when no cookie is present or it no
  longer matches a live session — logging out an already-invalid session
  is not an error.

The `require_admin` dependency that *guards* other Admin_API routes using
the session this router issues is implemented separately (task 6.5); this
module only issues/invalidates sessions via direct DB lookups.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from envvault.admin_credentials import verify_password
from envvault.admin_sessions import create_admin_session, hash_session_id, invalidate_session
from envvault.audit import AuditLogger
from envvault.db import get_db_session
from envvault.models import AdminCredential, AdminSession

router = APIRouter(prefix="/auth", tags=["auth"])

SESSION_COOKIE_NAME = "envvault_session"

_audit_logger = AuditLogger()

#: Single fixed error, returned identically regardless of which
#: sub-condition (unknown username, wrong password, or malformed/missing
#: input) triggered it, per Req 6.2 and design.md's Error Handling
#: section. Login intentionally parses its own request body (rather than
#: a Pydantic model parameter) so a malformed/missing-field body funnels
#: through this exact same exception path instead of FastAPI's default
#: 422 validation-error shape.
_INVALID_CREDENTIALS_ERROR = HTTPException(status_code=401, detail={"message": "Invalid credentials"})


async def _parse_login_credentials(request: Request) -> tuple[str, str]:
    """Parse `username`/`password` strings out of the raw request body.

    Raises `_INVALID_CREDENTIALS_ERROR` for any malformed input (invalid
    JSON, missing fields, or non-string values) so malformed input is
    indistinguishable from a wrong-password/unknown-username failure.
    """

    try:
        body = await request.json()
    except Exception:
        raise _INVALID_CREDENTIALS_ERROR from None

    if not isinstance(body, dict):
        raise _INVALID_CREDENTIALS_ERROR

    username = body.get("username")
    password = body.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        raise _INVALID_CREDENTIALS_ERROR

    return username, password


def _cookie_is_secure(request: Request) -> bool:
    """Whether to mark the session cookie `Secure`.

    Per design.md's Security Considerations, the cookie is marked `Secure`
    whenever the app detects it is behind `X-Forwarded-Proto: https`.
    """

    return request.headers.get("x-forwarded-proto") == "https"


@router.post("/login")
async def login(
    request: Request,
    response: Response,
    db_session: Session = Depends(get_db_session),
) -> dict[str, str]:
    """Validate the submitted username/password and, on success, issue an
    `AdminSession`.

    Requirements: 6.1, 6.2
    """

    username, password = await _parse_login_credentials(request)

    admin_credential = db_session.scalar(select(AdminCredential).where(AdminCredential.username == username))

    # One shared failure path: whether the input was malformed, the
    # username doesn't exist, or the password doesn't match, the same
    # exception is raised so the response never indicates which
    # sub-condition was wrong or whether the username exists.
    if admin_credential is None or not verify_password(password, admin_credential.password_hash):
        raise _INVALID_CREDENTIALS_ERROR

    _session_row, raw_session_id = create_admin_session(db_session, admin_credential.id)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_session_id,
        httponly=True,
        samesite="lax",
        secure=_cookie_is_secure(request),
        path="/",
    )

    _audit_logger.record(
        db_session,
        actor=admin_credential.username,
        action="admin.login",
        resource_type="admin_credential",
        resource_id=admin_credential.id,
        outcome="success",
        reason="admin_login_succeeded",
    )

    return {"status": "ok"}


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db_session: Session = Depends(get_db_session),
) -> dict[str, str]:
    """Invalidate the `AdminSession` matching the session cookie, if any.

    Always returns success, whether or not a live session was found —
    logging out an already-invalid or missing session is not an error.

    Requirements: 6.5
    """

    raw_session_id = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_session_id:
        session_hash = hash_session_id(raw_session_id)
        session_row = db_session.scalar(
            select(AdminSession).where(AdminSession.session_id_hash == session_hash)
        )
        was_invalidated = invalidate_session(db_session, raw_session_id)
        if was_invalidated:
            # Prefer the resolvable Admin_Credential id; the session hash
            # is already non-secret (just a lookup key) and used only as
            # a fallback if the credential can't be resolved for some
            # reason.
            resource_id = session_row.admin_credential_id if session_row is not None else session_hash
            _audit_logger.record(
                db_session,
                actor=(
                    db_session.get(AdminCredential, session_row.admin_credential_id).username
                    if session_row is not None
                    else "unknown"
                ),
                action="admin.logout",
                resource_type="admin_credential",
                resource_id=resource_id,
                outcome="success",
                reason="admin_logout_succeeded",
            )

    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"status": "ok"}
