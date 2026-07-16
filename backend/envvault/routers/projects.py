"""Admin_API Project management endpoints: create, list, delete.

Implements:

- `POST /admin/api/projects` (Req 1.1, 1.2, 1.3): trims leading/trailing
  whitespace from the submitted name, rejects an empty-after-trim or
  >100-character-after-trim name with HTTP 422
  `{"field": "name", "message": "..."}`, and rejects a name whose trimmed,
  lowercased form (`name_normalized`) matches an existing Project's with
  the same 422 shape. On success, creates the Project using the *trimmed*
  name (not the raw input) and returns HTTP 201 with
  `{id, name, environment_count, created_at}`.
- `GET /admin/api/projects` (Req 1.5): returns every Project ordered by
  `created_at` ascending, each annotated with its Environment count via a
  single grouped count query (rather than loading every Environment row).
- `DELETE /admin/api/projects/{id}` (Req 1.4, 1.6, 8.5): requires
  `{"confirm": true}` in the request body — any other value (missing,
  `false`, or a malformed body) is rejected with HTTP 422 without deleting
  anything, regardless of whether the Project id exists. A nonexistent
  Project id returns HTTP 404 via the shared `get_or_404` helper. Once
  confirmed, deletes the Project; cascading removal of its Environments,
  Variables, and API_Tokens (including Environment-scoped ones) is
  enforced by the ORM `cascade="all, delete-orphan"` relationships and the
  DB-level `ON DELETE CASCADE` foreign keys defined on those models.

All three endpoints are guarded by `require_admin` (Req 6.4).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from envvault.audit import AuditLogger
from envvault.auth_dependencies import require_admin
from envvault.db import get_db_session
from envvault.errors import get_or_404
from envvault.models import AdminCredential, Environment, Project

router = APIRouter(prefix="/projects", tags=["projects"])

_audit_logger = AuditLogger()

_MAX_NAME_LENGTH = 100


class ProjectCreateRequest(BaseModel):
    name: str


class ProjectDeleteRequest(BaseModel):
    confirm: bool = False


def _project_response(project: Project, environment_count: int) -> dict[str, object]:
    return {
        "id": project.id,
        "name": project.name,
        "environment_count": environment_count,
        "created_at": project.created_at.isoformat(),
    }


@router.post("", status_code=201)
def create_project(
    request: ProjectCreateRequest,
    db_session: Session = Depends(get_db_session),
    admin: AdminCredential = Depends(require_admin),
) -> dict[str, object]:
    """Create a Project from a trimmed, validated, unique name.

    Requirements: 1.1, 1.2, 1.3
    """

    trimmed_name = request.name.strip()
    if not trimmed_name or len(trimmed_name) > _MAX_NAME_LENGTH:
        raise HTTPException(
            status_code=422,
            detail={
                "field": "name",
                "message": f"Project name must be between 1 and {_MAX_NAME_LENGTH} characters after trimming whitespace",
            },
        )

    name_normalized = trimmed_name.lower()
    existing = db_session.scalar(select(Project).where(Project.name_normalized == name_normalized))
    if existing is not None:
        raise HTTPException(
            status_code=422,
            detail={"field": "name", "message": "Project name is already in use"},
        )

    project = Project(name=trimmed_name, name_normalized=name_normalized)
    db_session.add(project)
    db_session.commit()

    _audit_logger.record(
        db_session,
        actor=admin.username,
        action="project.create",
        resource_type="project",
        resource_id=project.id,
        outcome="success",
        reason="admin_created_project",
    )

    return _project_response(project, environment_count=0)


@router.get("")
def list_projects(
    db_session: Session = Depends(get_db_session),
    _admin: AdminCredential = Depends(require_admin),
) -> list[dict[str, object]]:
    """List all Projects ordered by `created_at` ascending, with Environment counts.

    Requirements: 1.5
    """

    projects = list(db_session.scalars(select(Project).order_by(Project.created_at.asc())))
    counts = dict(
        db_session.execute(
            select(Environment.project_id, func.count(Environment.id)).group_by(Environment.project_id)
        ).all()
    )

    return [_project_response(project, counts.get(project.id, 0)) for project in projects]


@router.delete("/{project_id}")
def delete_project(
    project_id: str,
    request: ProjectDeleteRequest,
    db_session: Session = Depends(get_db_session),
    admin: AdminCredential = Depends(require_admin),
) -> dict[str, str]:
    """Delete a Project, cascading to its Environments/Variables/API_Tokens.

    Requires `{"confirm": true}`; any other value is rejected with HTTP
    422 without deleting anything, checked before the not-found lookup so
    an unconfirmed request never leaks whether the id exists via a
    different status code.

    Requirements: 1.4, 1.6, 8.5
    """

    if request.confirm is not True:
        raise HTTPException(
            status_code=422,
            detail={"message": "Deletion requires explicit confirmation"},
        )

    project = get_or_404(db_session, Project, project_id, "Project not found")
    db_session.delete(project)
    db_session.commit()

    _audit_logger.record(
        db_session,
        actor=admin.username,
        action="project.delete",
        resource_type="project",
        resource_id=project_id,
        outcome="success",
        reason="admin_deleted_project",
    )

    return {"status": "ok"}
