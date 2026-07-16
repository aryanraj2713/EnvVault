"""External_API auth dependency (`require_api_token`).

Implements design.md's "External_API auth (`require_api_token`)" section:
guards every External_API route by validating a presented API_Token in
three strictly ordered steps, returning the resolved `Environment` on
success so route handlers (task 14.4) can query its Variables directly
(`environment.project` is available via the ORM relationship if a
handler also needs the `Project`).

Chosen structure (documented per the task's request to record this
decision): a single **unified** dependency rather than a dependency plus
a separately-called `check_token_scope` helper. FastAPI populates
`Request.path_params` with the matched route's path parameters even
inside a `Depends()`, so the scope check can read
`request.path_params.get("project")` / `request.path_params.get("environment")`
directly instead of route handlers calling a second function explicitly.
This keeps all three precedence steps in one function with a single,
easy-to-audit control-flow path. Contract for task 14.4: every
External_API route that depends on `require_api_token` MUST declare its
path parameters as `{project}` and `{environment}` (matching design.md's
Endpoints table, e.g.
`/api/v1/projects/{project}/environments/{environment}/variables`) so
this dependency can resolve them.

Precedence order (Req 5.9), enforced structurally by early `raise`s so
only the highest-precedence applicable error is ever returned:

1. **Format check (401)** — the presented token must be
   `Authorization: Bearer <token>` where `<token>` matches the fixed
   generated format (`evt_` + 43 URL-safe base64 chars, see
   `api_tokens.generate_api_token`). Missing header, wrong scheme, or a
   non-matching value → 401, raised before any DB query (Req 5.2).
2. **Revocation check (401)** — hash the token and look it up. If a row
   is found and `revoked_at IS NOT NULL` → 401 (Req 5.4). This runs
   before the scope check below, so a token that is both revoked and
   out-of-scope still resolves to 401, not 403.
3. **Scope check (403)** — folds two distinct failure causes into one
   response so neither is distinguishable to the caller (Req 5.3):
   - the token hash was not found in the DB at all (there is no row to
     check revocation against, so this can only be a scope/authorization
     failure by elimination);
   - the token was found, is not revoked, but does not authorize the
     resolved Project/Environment, or the named Project or Environment
     does not exist.
   A token authorizes a Project/Environment pair if either
   `environment_id IS NULL AND project_id` matches the resolved Project
   (project-wide token), or `environment_id` matches the resolved
   Environment (environment-specific token).
"""

from __future__ import annotations

import re

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from envvault.api_tokens import TOKEN_VALUE_PREFIX, hash_api_token
from envvault.audit import AuditLogger
from envvault.db import get_db_session
from envvault.models import APIToken, Environment, Project

#: Fixed generated format: literal `evt_` prefix + exactly 43 URL-safe
#: base64 characters, matching `api_tokens.generate_api_token`'s output.
_TOKEN_FORMAT_RE = re.compile(rf"^{re.escape(TOKEN_VALUE_PREFIX)}[A-Za-z0-9_-]{{43}}$")

#: Single fixed 401 for a missing/malformed/revoked token (Req 5.2, 5.4).
_UNAUTHORIZED_ERROR = HTTPException(status_code=401, detail={"message": "Invalid or missing API token"})

#: Single fixed 403 for an out-of-scope, not-found, or nonexistent-target
#: token, deliberately identical in every sub-case (Req 5.3).
_FORBIDDEN_ERROR = HTTPException(
    status_code=403, detail={"message": "Not authorized for the requested Project or Environment"}
)

#: The External_API has no admin/human identity concept; rejections are
#: audited under this fixed placeholder actor (Req 14.4).
_EXTERNAL_API_ACTOR = "external_api_client"

_audit_logger = AuditLogger()


def _resource_id(request: Request) -> str:
    """Return a readable resource identifier for audit entries.

    Prefers the `project`/`environment` path parameters (joined as
    `"{project}/{environment}"`) when present, since those are already
    known, non-secret identifiers; falls back to the raw request path
    otherwise.
    """

    project_name = request.path_params.get("project")
    environment_name = request.path_params.get("environment")
    if project_name and environment_name:
        return f"{project_name}/{environment_name}"
    if project_name:
        return str(project_name)
    return request.url.path


def _audit_rejection(db_session: Session, request: Request, *, outcome: str, reason: str) -> None:
    _audit_logger.record(
        db_session,
        actor=_EXTERNAL_API_ACTOR,
        action="external_api.access",
        resource_type="external_api",
        resource_id=_resource_id(request),
        outcome=outcome,
        reason=reason,
    )


def _extract_bearer_token(request: Request) -> str | None:
    """Return the raw token from an `Authorization: Bearer <token>` header, if present."""

    header = request.headers.get("authorization")
    if not header:
        return None

    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None

    return token


def require_api_token(
    request: Request,
    db_session: Session = Depends(get_db_session),
) -> Environment:
    """FastAPI dependency guarding External_API routes.

    Validates format, then revocation, then scope, in that strict order
    (Req 5.9), returning the resolved `Environment` on success. Route
    handlers depending on this MUST use `{project}`/`{environment}` path
    parameter names (see module docstring).

    Requirements: 5.2, 5.3, 5.4, 5.9
    """

    # Step 1: format check, before any DB lookup (Req 5.2).
    raw_token = _extract_bearer_token(request)
    if raw_token is None or _TOKEN_FORMAT_RE.fullmatch(raw_token) is None:
        _audit_rejection(db_session, request, outcome="unauthorized", reason="missing_or_malformed_token")
        raise _UNAUTHORIZED_ERROR

    api_token = db_session.scalar(select(APIToken).where(APIToken.token_hash == hash_api_token(raw_token)))

    # Step 2: revocation check, before the scope check (Req 5.4, 5.9).
    if api_token is not None and api_token.revoked_at is not None:
        _audit_rejection(db_session, request, outcome="unauthorized", reason="revoked_token")
        raise _UNAUTHORIZED_ERROR

    # Step 3: scope check. A token hash that was never found can only be
    # a scope/authorization failure (there is no row to have been
    # revoked), so it falls through to the same 403 as "found but
    # out-of-scope" (Req 5.3).
    if api_token is None:
        _audit_rejection(
            db_session, request, outcome="forbidden", reason="out_of_scope_or_nonexistent_target"
        )
        raise _FORBIDDEN_ERROR

    project_name = request.path_params.get("project")
    project = (
        db_session.scalar(select(Project).where(Project.name == project_name)) if project_name else None
    )
    if project is None:
        _audit_rejection(
            db_session, request, outcome="forbidden", reason="out_of_scope_or_nonexistent_target"
        )
        raise _FORBIDDEN_ERROR

    environment_name = request.path_params.get("environment")
    environment = (
        db_session.scalar(
            select(Environment).where(
                Environment.project_id == project.id, Environment.name == environment_name
            )
        )
        if environment_name
        else None
    )
    if environment is None:
        _audit_rejection(
            db_session, request, outcome="forbidden", reason="out_of_scope_or_nonexistent_target"
        )
        raise _FORBIDDEN_ERROR

    authorized = (api_token.environment_id is None and api_token.project_id == project.id) or (
        api_token.environment_id == environment.id
    )
    if not authorized:
        _audit_rejection(
            db_session, request, outcome="forbidden", reason="out_of_scope_or_nonexistent_target"
        )
        raise _FORBIDDEN_ERROR

    return environment
