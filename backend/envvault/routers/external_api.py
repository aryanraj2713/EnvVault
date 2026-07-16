"""External_API Variable retrieval endpoints for CI/CD clients.

Implements:

- `GET /api/v1/projects/{project}/environments/{environment}/variables`
  (Req 5.1): returns every Variable scoped to the token-resolved
  Environment as `{key, value, secret_flag}`, decrypting Secret_Variable
  values via the Encryption_Service. An Environment with no Variables
  returns `[]`, not an error.
- `GET /api/v1/projects/{project}/environments/{environment}/variables/{key}`
  (Req 5.5, 5.6): performs an exact, case-sensitive match of `key` against
  Variable Keys within the resolved Environment and returns
  `{key, value, secret_flag}` with the decrypted Value; a Key that doesn't
  exactly match returns HTTP 404 `{"message": "Variable not found"}`.
- `GET /api/v1/projects/{project}/environments/{environment}/export`
  (Req 5.7): returns every Variable of the resolved Environment as
  Dotenv_Export text (`KEY=VALUE` lines, one per Variable, secrets
  decrypted, newline-joined, empty string if none) with
  `Content-Type: text/plain`, not a JSON response.

All three routes depend on `require_api_token`, which resolves and
returns the Environment the presented API_Token is authorized for (Req
5.2, 5.3, 5.4, 5.9). Because every query below is scoped to
`environment.id` as returned by that dependency, a Variable belonging to
a different Project or Environment can never be read through these
routes (Req 5.8) — there is no additional code path by which an
out-of-scope Variable could be reached.

Decryption failures reuse the same translation as the Admin_API's
Variable router (`variables._decrypt`): `MasterKeyNotConfigured` becomes
HTTP 503 `{"message": "Master key is not configured"}`, and
`DecryptionFailed` becomes HTTP 500 `{"message": "Unable to decrypt value"}`.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from envvault.api_auth import require_api_token
from envvault.db import get_db_session
from envvault.encryption import EncryptionService
from envvault.models import Environment, Variable
from envvault.routers.variables import _decrypt, get_encryption_service

router = APIRouter(tags=["external-api"])


def _resolve_value(variable: Variable, encryption_service: EncryptionService) -> str:
    """Return `variable`'s Value, decrypting it via the Encryption_Service if it is secret."""

    if variable.secret_flag:
        return _decrypt(encryption_service, variable.value_encrypted)
    return variable.value_plaintext


def _variable_response(variable: Variable, value: str) -> dict[str, object]:
    return {"key": variable.key, "value": value, "secret_flag": variable.secret_flag}


@router.get("/projects/{project}/environments/{environment}/variables")
def list_variables(
    db_session: Session = Depends(get_db_session),
    encryption_service: EncryptionService = Depends(get_encryption_service),
    environment: Environment = Depends(require_api_token),
) -> list[dict[str, object]]:
    """List every Variable in the resolved Environment, decrypted.

    Requirements: 5.1, 5.8
    """

    variables = list(
        db_session.scalars(select(Variable).where(Variable.environment_id == environment.id))
    )

    return [
        _variable_response(variable, _resolve_value(variable, encryption_service)) for variable in variables
    ]


@router.get("/projects/{project}/environments/{environment}/variables/{key}")
def get_variable(
    key: str,
    db_session: Session = Depends(get_db_session),
    encryption_service: EncryptionService = Depends(get_encryption_service),
    environment: Environment = Depends(require_api_token),
) -> dict[str, object]:
    """Fetch a single Variable by exact, case-sensitive Key match.

    Requirements: 5.5, 5.6, 5.8
    """

    variable = db_session.scalar(
        select(Variable).where(Variable.environment_id == environment.id, Variable.key == key)
    )
    if variable is None:
        raise HTTPException(status_code=404, detail={"message": "Variable not found"})

    return _variable_response(variable, _resolve_value(variable, encryption_service))


@router.get("/projects/{project}/environments/{environment}/export")
def export_variables(
    db_session: Session = Depends(get_db_session),
    encryption_service: EncryptionService = Depends(get_encryption_service),
    environment: Environment = Depends(require_api_token),
) -> PlainTextResponse:
    """Return every Variable of the resolved Environment as Dotenv_Export text.

    Requirements: 5.7, 5.8
    """

    variables = list(
        db_session.scalars(select(Variable).where(Variable.environment_id == environment.id))
    )

    lines = [f"{variable.key}={_resolve_value(variable, encryption_service)}" for variable in variables]

    return PlainTextResponse("\n".join(lines))
