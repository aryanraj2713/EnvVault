"""Admin_API API_Token management endpoints: create, list, revoke.

Implements:

- `POST /admin/api/projects/{project_id}/tokens` (Req 7.1, 7.2, 7.4, 7.5,
  7.6): looks up the parent Project via `get_or_404` (404 if it doesn't
  exist). The request body's `environment_id` is optional; when omitted
  (or `null`), the created API_Token is Project-wide (Req 7.1). When
  present, the referenced Environment is looked up and its `project_id`
  is checked against the URL's `project_id` — an Environment that exists
  but belongs to a *different* Project is treated identically to a
  nonexistent Environment (404 `"Environment not found"`), so the
  response never reveals whether an Environment id exists under another
  Project (Req 7.4). A raw token value is generated via
  `generate_api_token`, only its SHA-256 hash and display prefix are
  persisted (Req 7.6), and the full raw value is included in the create
  response's `token` field — the one and only place it ever appears
  (Req 7.5).
- `GET /admin/api/projects/{project_id}/tokens` (Req 7.7): looks up the
  Project via `get_or_404`, then returns every APIToken with that
  `project_id` — this naturally includes both Project-wide tokens
  (`environment_id IS NULL`) and every Environment-scoped token under
  the Project, since an Environment-scoped token's `project_id` column
  is always set to its parent Project's id. Never includes the full
  token value or hash.
- `POST /admin/api/tokens/{token_id}/revoke` (Req 7.8, 7.9): looks up the
  APIToken via `get_or_404` (404 if it doesn't exist). If already
  revoked, rejects with HTTP 409 `{"message": "..."}` without changing
  anything. Otherwise sets `revoked_at` to the current UTC time and
  returns the updated summary.

All three endpoints are guarded by `require_admin` (Req 6.4).
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from envvault.api_tokens import generate_api_token, hash_api_token, token_display_prefix
from envvault.audit import AuditLogger
from envvault.auth_dependencies import require_admin
from envvault.db import get_db_session
from envvault.errors import get_or_404
from envvault.models import AdminCredential, APIToken, Environment, Project

router = APIRouter(tags=["tokens"])

_audit_logger = AuditLogger()

_ALREADY_REVOKED_ERROR = HTTPException(
    status_code=409, detail={"message": "API_Token is already revoked"}
)


class TokenCreateRequest(BaseModel):
    environment_id: str | None = None


def _token_summary(token: APIToken) -> dict[str, object]:
    return {
        "id": token.id,
        "project_id": token.project_id,
        "environment_id": token.environment_id,
        "token_prefix": token.token_prefix,
        "created_at": token.created_at.isoformat(),
        "revoked_at": token.revoked_at.isoformat() if token.revoked_at is not None else None,
    }


@router.post("/projects/{project_id}/tokens", status_code=201)
def create_token(
    project_id: str,
    request: TokenCreateRequest,
    db_session: Session = Depends(get_db_session),
    admin: AdminCredential = Depends(require_admin),
) -> dict[str, object]:
    """Create an API_Token scoped to a Project or a Project-Environment pair.

    Requirements: 7.1, 7.2, 7.4, 7.5, 7.6
    """

    get_or_404(db_session, Project, project_id, "Project not found")

    environment_id = request.environment_id
    if environment_id is not None:
        environment = db_session.get(Environment, environment_id)
        if environment is None or environment.project_id != project_id:
            raise HTTPException(status_code=404, detail={"message": "Environment not found"})

    raw_token = generate_api_token()
    token = APIToken(
        project_id=project_id,
        environment_id=environment_id,
        token_hash=hash_api_token(raw_token),
        token_prefix=token_display_prefix(raw_token),
    )
    db_session.add(token)
    db_session.commit()

    # CRITICAL: only the token's id — never `raw_token` — is passed to
    # the audit call.
    _audit_logger.record(
        db_session,
        actor=admin.username,
        action="api_token.create",
        resource_type="api_token",
        resource_id=token.id,
        outcome="success",
        reason="admin_created_api_token",
    )

    return {**_token_summary(token), "token": raw_token}


@router.get("/projects/{project_id}/tokens")
def list_tokens(
    project_id: str,
    db_session: Session = Depends(get_db_session),
    _admin: AdminCredential = Depends(require_admin),
) -> list[dict[str, object]]:
    """List every API_Token scoped to a Project or to any Environment within it.

    Never includes the full token value or hash.

    Requirements: 7.7
    """

    get_or_404(db_session, Project, project_id, "Project not found")

    tokens = list(db_session.scalars(select(APIToken).where(APIToken.project_id == project_id)))

    return [_token_summary(token) for token in tokens]


@router.post("/tokens/{token_id}/revoke")
def revoke_token(
    token_id: str,
    db_session: Session = Depends(get_db_session),
    admin: AdminCredential = Depends(require_admin),
) -> dict[str, object]:
    """Revoke an API_Token, rejecting an already-revoked or nonexistent token.

    Requirements: 7.8, 7.9
    """

    token = get_or_404(db_session, APIToken, token_id, "API_Token not found")

    if token.revoked_at is not None:
        raise _ALREADY_REVOKED_ERROR

    token.revoked_at = datetime.now(timezone.utc)
    db_session.commit()

    _audit_logger.record(
        db_session,
        actor=admin.username,
        action="api_token.revoke",
        resource_type="api_token",
        resource_id=token_id,
        outcome="success",
        reason="admin_revoked_api_token",
    )

    return _token_summary(token)
