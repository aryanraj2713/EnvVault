"""Admin_API Environment management endpoints: create, list, delete.

Implements:

- `POST /admin/api/projects/{project_id}/environments` (Req 2.1, 2.2, 2.3,
  2.4, 2.5): looks up the parent Project via `get_or_404` (404 if the
  Project doesn't exist), validates the *raw, untrimmed* name is 1-100
  characters long and contains only letters, digits, hyphens, and
  underscores (Environment names are format-restricted, unlike Project
  names, and are not trimmed), and rejects a name whose lowercased form
  (`name_normalized`) matches an existing Environment's *within the same
  Project* with HTTP 422 `{"field": "name", "message": "..."}`. Two
  different Projects may each contain an Environment with the same name
  without conflict, since uniqueness is checked scoped to `project_id`
  (Req 2.4). On success, creates the Environment scoped to that Project
  and returns HTTP 201 with `{id, name, project_id, created_at}`.
- `GET /admin/api/projects/{project_id}/environments` (Req 2.8): looks up
  the Project via `get_or_404` first (404 if it doesn't exist), then
  returns every Environment scoped to that Project, ordered by
  `created_at` ascending, as `{id, name, project_id, created_at}`.
- `DELETE /admin/api/environments/{environment_id}` (Req 2.6, 2.7, 8.5):
  requires `{"confirm": true}` in the request body — any other value
  (missing, `false`, or a malformed body) is rejected with HTTP 422
  without deleting anything, checked before the not-found lookup so an
  unconfirmed request never leaks whether the id exists via a different
  status code. A nonexistent Environment id returns HTTP 404 via the
  shared `get_or_404` helper. Once confirmed, deletes the Environment;
  cascading removal of its Variables and invalidation (deletion) of every
  API_Token scoped to that Environment is enforced by the ORM
  `cascade="all, delete-orphan"` relationships and the DB-level
  `ON DELETE CASCADE` foreign keys defined on those models. A deleted
  API_Token row can never again be presented for authentication, which
  satisfies "invalidate" without any separate revocation step.

All three endpoints are guarded by `require_admin` (Req 6.4).
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from envvault.audit import AuditLogger
from envvault.auth_dependencies import require_admin
from envvault.db import get_db_session
from envvault.errors import get_or_404
from envvault.models import AdminCredential, Environment, Project

router = APIRouter(tags=["environments"])

_audit_logger = AuditLogger()

_MAX_NAME_LENGTH = 100
_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


class EnvironmentCreateRequest(BaseModel):
    name: str


class EnvironmentDeleteRequest(BaseModel):
    confirm: bool = False


def _environment_response(environment: Environment) -> dict[str, object]:
    return {
        "id": environment.id,
        "name": environment.name,
        "project_id": environment.project_id,
        "created_at": environment.created_at.isoformat(),
    }


@router.post("/projects/{project_id}/environments", status_code=201)
def create_environment(
    project_id: str,
    request: EnvironmentCreateRequest,
    db_session: Session = Depends(get_db_session),
    admin: AdminCredential = Depends(require_admin),
) -> dict[str, object]:
    """Create an Environment from a validated, per-Project-unique name.

    Requirements: 2.1, 2.2, 2.3, 2.4, 2.5
    """

    get_or_404(db_session, Project, project_id, "Project not found")

    name = request.name
    if not name or len(name) > _MAX_NAME_LENGTH or not _NAME_PATTERN.match(name):
        raise HTTPException(
            status_code=422,
            detail={
                "field": "name",
                "message": (
                    f"Environment name must be between 1 and {_MAX_NAME_LENGTH} characters "
                    "and contain only letters, digits, hyphens, and underscores"
                ),
            },
        )

    name_normalized = name.lower()
    existing = db_session.scalar(
        select(Environment).where(
            Environment.project_id == project_id,
            Environment.name_normalized == name_normalized,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=422,
            detail={"field": "name", "message": "Environment name is already in use within this Project"},
        )

    environment = Environment(project_id=project_id, name=name, name_normalized=name_normalized)
    db_session.add(environment)
    db_session.commit()

    _audit_logger.record(
        db_session,
        actor=admin.username,
        action="environment.create",
        resource_type="environment",
        resource_id=environment.id,
        outcome="success",
        reason="admin_created_environment",
    )

    return _environment_response(environment)


@router.get("/projects/{project_id}/environments")
def list_environments(
    project_id: str,
    db_session: Session = Depends(get_db_session),
    _admin: AdminCredential = Depends(require_admin),
) -> list[dict[str, object]]:
    """List all Environments scoped to a Project, ordered by `created_at` ascending.

    Requirements: 2.8
    """

    get_or_404(db_session, Project, project_id, "Project not found")

    environments = list(
        db_session.scalars(
            select(Environment)
            .where(Environment.project_id == project_id)
            .order_by(Environment.created_at.asc())
        )
    )

    return [_environment_response(environment) for environment in environments]


@router.delete("/environments/{environment_id}")
def delete_environment(
    environment_id: str,
    request: EnvironmentDeleteRequest,
    db_session: Session = Depends(get_db_session),
    admin: AdminCredential = Depends(require_admin),
) -> dict[str, str]:
    """Delete an Environment, cascading to its Variables and API_Tokens.

    Requires `{"confirm": true}`; any other value is rejected with HTTP
    422 without deleting anything.

    Requirements: 2.6, 2.7, 8.5
    """

    if request.confirm is not True:
        raise HTTPException(
            status_code=422,
            detail={"message": "Deletion requires explicit confirmation"},
        )

    environment = get_or_404(db_session, Environment, environment_id, "Environment not found")
    db_session.delete(environment)
    db_session.commit()

    _audit_logger.record(
        db_session,
        actor=admin.username,
        action="environment.delete",
        resource_type="environment",
        resource_id=environment_id,
        outcome="success",
        reason="admin_deleted_environment",
    )

    return {"status": "ok"}
