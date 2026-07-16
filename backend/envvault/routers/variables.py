"""Admin_API Variable management endpoints: create, update, delete, list, reveal.

Implements:

- `POST /admin/api/environments/{environment_id}/variables` (Req 3.1, 3.2,
  3.3, 4.1, 4.2): looks up the parent Environment via `get_or_404` (404 if
  it doesn't exist), validates Key (non-empty, at most 255 characters,
  containing only letters, digits, and underscores — a single regex check
  that also rejects whitespace-only Keys) and Value (at most 65,536
  characters) with HTTP 422 `{"field": "...", "message": "..."}` on
  failure, and rejects a Key that exactly (case-sensitively) matches an
  existing Key *within the same Environment* with the same 422 shape
  (Req 3.2). `secret_flag` defaults to `false` when omitted (Req 3.1). If
  `secret_flag` is true, the submitted Value is encrypted via the
  Encryption_Service and stored only as `value_encrypted`; otherwise it is
  stored only as `value_plaintext` (Req 4.1, 4.2). Returns HTTP 201 with
  `{id, key, value, secret_flag}`, where `value` is the value as submitted
  (never re-decrypted for the create response).
- `PUT /admin/api/variables/{variable_id}` (Req 3.3, 3.4, 3.5, 4.8, 4.9):
  looks up the Variable via `get_or_404`. `key` is optional in the request
  body; if present and different from the Variable's current Key, the
  request is rejected with HTTP 422 `{"field": "key", "message": "..."}`
  indicating a Variable's Key cannot be changed after creation (Req 3.4) —
  Key immutability is enforced this way rather than silently ignoring a
  submitted Key. `value` and `secret_flag` are both required in the body
  (unlike create, `secret_flag` has no default on update: the caller must
  state the Variable's new Secret_Flag explicitly, since an omitted value
  defaulting to `false` could otherwise silently un-secret a Secret_Variable).
  Value is validated with the identical length check used on create (Req
  3.3). The storage columns are re-derived from scratch from the *new*
  `secret_flag`/`value` exactly as in create (encrypt if secret, store
  plain otherwise) rather than special-casing the four Secret_Flag
  transition combinations — this correctly satisfies Req 4.8 (true→false:
  new value stored as Plaintext_Value) and Req 4.9 (false→true: new value
  stored as Encrypted_Value) as well as the same-state cases (Req 3.5).
  Returns HTTP 200 with `{id, key, value, secret_flag}` (value as
  submitted, matching create's response shape).
- `DELETE /admin/api/variables/{variable_id}` (Req 3.6): `get_or_404`,
  delete, return `{"status": "ok"}`.
- `GET /admin/api/environments/{environment_id}/variables` (Req 3.7):
  looks up the Environment via `get_or_404`, then returns every Variable
  scoped to it as `{id, key, secret_flag, value}`, where `value` is the
  Plaintext_Value for non-secret Variables and `null` for every
  Secret_Variable — the Encrypted_Value is never read or decrypted for
  this endpoint, so a Secret_Variable's content can never appear in the
  list response.
- `POST /admin/api/variables/{variable_id}/reveal` (Req 3.8, 4.3): looks up
  the Variable via `get_or_404`. Returns `{"value": ...}`: the
  Plaintext_Value directly for a non-secret Variable, or the
  Encryption_Service-decrypted value for a Secret_Variable — reveal is
  implemented as "return this Variable's current Value, decrypting if
  necessary" rather than being restricted to Secret_Variable entries only,
  since revealing an already-plaintext Value is trivially safe and this
  keeps the endpoint's behavior uniform regardless of Secret_Flag.

All five endpoints are guarded by `require_admin` (Req 6.4). Encryption
failures propagate as `{"message": "..."}` errors per design.md's Error
Handling section: `MasterKeyNotConfigured` becomes HTTP 503
`{"message": "Master key is not configured"}`, and `DecryptionFailed`
becomes HTTP 500 `{"message": "Unable to decrypt value"}`.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from envvault.audit import AuditLogger
from envvault.auth_dependencies import require_admin
from envvault.config import get_settings
from envvault.db import get_db_session
from envvault.encryption import DecryptionFailed, EncryptionService, MasterKeyNotConfigured
from envvault.errors import get_or_404
from envvault.models import AdminCredential, Environment, Variable

router = APIRouter(tags=["variables"])

_audit_logger = AuditLogger()

_MAX_KEY_LENGTH = 255
_MAX_VALUE_LENGTH = 65536
_KEY_PATTERN = re.compile(rf"^[A-Za-z0-9_]{{1,{_MAX_KEY_LENGTH}}}$")

_MASTER_KEY_NOT_CONFIGURED_ERROR = HTTPException(
    status_code=503, detail={"message": "Master key is not configured"}
)
_DECRYPTION_FAILED_ERROR = HTTPException(status_code=500, detail={"message": "Unable to decrypt value"})


class VariableCreateRequest(BaseModel):
    key: str
    value: str
    secret_flag: bool = False


class VariableUpdateRequest(BaseModel):
    key: str | None = None
    value: str
    secret_flag: bool


def get_encryption_service() -> EncryptionService:
    """FastAPI dependency returning an `EncryptionService` for the current Master_Key.

    A fresh instance is constructed per request (cheap: no encryption work
    happens until `encrypt`/`decrypt` is actually called) so a Master_Key
    change via `get_settings.cache_clear()` (as tests do) always takes
    effect immediately, rather than caching a stale instance.
    """

    settings = get_settings()
    return EncryptionService(settings.master_key)


def _validate_key(key: str) -> None:
    if not _KEY_PATTERN.match(key):
        raise HTTPException(
            status_code=422,
            detail={
                "field": "key",
                "message": (
                    f"Key must be non-empty, at most {_MAX_KEY_LENGTH} characters, "
                    "and contain only letters, digits, and underscores"
                ),
            },
        )


def _validate_value(value: str) -> None:
    if len(value) > _MAX_VALUE_LENGTH:
        raise HTTPException(
            status_code=422,
            detail={
                "field": "value",
                "message": f"Value must be at most {_MAX_VALUE_LENGTH} characters",
            },
        )


def _encrypt(encryption_service: EncryptionService, plaintext: str) -> str:
    try:
        return encryption_service.encrypt(plaintext)
    except MasterKeyNotConfigured:
        raise _MASTER_KEY_NOT_CONFIGURED_ERROR from None


def _decrypt(encryption_service: EncryptionService, ciphertext: str) -> str:
    try:
        return encryption_service.decrypt(ciphertext)
    except MasterKeyNotConfigured:
        raise _MASTER_KEY_NOT_CONFIGURED_ERROR from None
    except DecryptionFailed:
        raise _DECRYPTION_FAILED_ERROR from None


def _derive_storage(
    secret_flag: bool, value: str, encryption_service: EncryptionService
) -> tuple[str | None, str | None]:
    """Return `(value_plaintext, value_encrypted)` for the given Secret_Flag/Value.

    Encrypts via the Encryption_Service when `secret_flag` is true;
    otherwise stores the value directly. Exactly one element of the
    returned tuple is non-None, satisfying the Variable model's CHECK
    constraint.

    Requirements: 4.1, 4.2, 4.8, 4.9
    """

    if secret_flag:
        return None, _encrypt(encryption_service, value)
    return value, None


def _variable_response(variable: Variable, value: str) -> dict[str, object]:
    return {
        "id": variable.id,
        "key": variable.key,
        "value": value,
        "secret_flag": variable.secret_flag,
    }


@router.post("/environments/{environment_id}/variables", status_code=201)
def create_variable(
    environment_id: str,
    request: VariableCreateRequest,
    db_session: Session = Depends(get_db_session),
    encryption_service: EncryptionService = Depends(get_encryption_service),
    admin: AdminCredential = Depends(require_admin),
) -> dict[str, object]:
    """Create a Variable from a validated, per-Environment-unique Key.

    Requirements: 3.1, 3.2, 3.3, 4.1, 4.2
    """

    get_or_404(db_session, Environment, environment_id, "Environment not found")

    _validate_key(request.key)
    _validate_value(request.value)

    existing = db_session.scalar(
        select(Variable).where(
            Variable.environment_id == environment_id,
            Variable.key == request.key,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=422,
            detail={"field": "key", "message": "Key is already in use within this Environment"},
        )

    value_plaintext, value_encrypted = _derive_storage(request.secret_flag, request.value, encryption_service)

    variable = Variable(
        environment_id=environment_id,
        key=request.key,
        value_plaintext=value_plaintext,
        value_encrypted=value_encrypted,
        secret_flag=request.secret_flag,
    )
    db_session.add(variable)
    db_session.commit()

    _audit_logger.record(
        db_session,
        actor=admin.username,
        action="variable.create",
        resource_type="variable",
        resource_id=variable.id,
        outcome="success",
        reason="admin_created_variable",
    )

    return _variable_response(variable, request.value)


@router.put("/variables/{variable_id}")
def update_variable(
    variable_id: str,
    request: VariableUpdateRequest,
    db_session: Session = Depends(get_db_session),
    encryption_service: EncryptionService = Depends(get_encryption_service),
    admin: AdminCredential = Depends(require_admin),
) -> dict[str, object]:
    """Update a Variable's Value/Secret_Flag; Key is immutable.

    Requirements: 3.3, 3.4, 3.5, 4.8, 4.9
    """

    variable = get_or_404(db_session, Variable, variable_id, "Variable not found")

    if request.key is not None and request.key != variable.key:
        raise HTTPException(
            status_code=422,
            detail={"field": "key", "message": "A Variable's Key cannot be changed after creation"},
        )

    _validate_value(request.value)

    value_plaintext, value_encrypted = _derive_storage(
        request.secret_flag, request.value, encryption_service
    )

    variable.value_plaintext = value_plaintext
    variable.value_encrypted = value_encrypted
    variable.secret_flag = request.secret_flag
    db_session.commit()

    _audit_logger.record(
        db_session,
        actor=admin.username,
        action="variable.update",
        resource_type="variable",
        resource_id=variable_id,
        outcome="success",
        reason="admin_updated_variable",
    )

    return _variable_response(variable, request.value)


@router.delete("/variables/{variable_id}")
def delete_variable(
    variable_id: str,
    db_session: Session = Depends(get_db_session),
    admin: AdminCredential = Depends(require_admin),
) -> dict[str, str]:
    """Delete a Variable from its Environment.

    Requirements: 3.6
    """

    variable = get_or_404(db_session, Variable, variable_id, "Variable not found")
    db_session.delete(variable)
    db_session.commit()

    _audit_logger.record(
        db_session,
        actor=admin.username,
        action="variable.delete",
        resource_type="variable",
        resource_id=variable_id,
        outcome="success",
        reason="admin_deleted_variable",
    )

    return {"status": "ok"}


@router.get("/environments/{environment_id}/variables")
def list_variables(
    environment_id: str,
    db_session: Session = Depends(get_db_session),
    _admin: AdminCredential = Depends(require_admin),
) -> list[dict[str, object]]:
    """List all Variables scoped to an Environment, masking secret content.

    Never reads or decrypts `value_encrypted`; a Secret_Variable's `value`
    is always `null` in this response.

    Requirements: 3.7
    """

    get_or_404(db_session, Environment, environment_id, "Environment not found")

    variables = list(
        db_session.scalars(select(Variable).where(Variable.environment_id == environment_id))
    )

    return [
        {
            "id": variable.id,
            "key": variable.key,
            "secret_flag": variable.secret_flag,
            "value": variable.value_plaintext if not variable.secret_flag else None,
        }
        for variable in variables
    ]


@router.post("/variables/{variable_id}/reveal")
def reveal_variable(
    variable_id: str,
    db_session: Session = Depends(get_db_session),
    encryption_service: EncryptionService = Depends(get_encryption_service),
    admin: AdminCredential = Depends(require_admin),
) -> dict[str, str]:
    """Return a Variable's decrypted Plaintext_Value for this single request.

    Requirements: 3.8, 4.3
    """

    variable = get_or_404(db_session, Variable, variable_id, "Variable not found")

    if variable.secret_flag:
        value = _decrypt(encryption_service, variable.value_encrypted)
    else:
        value = variable.value_plaintext

    # CRITICAL: only the Variable's id — never `value` — is passed to the
    # audit call, per design.md's no-secrets-in-audit-log guarantee.
    _audit_logger.record(
        db_session,
        actor=admin.username,
        action="variable.reveal",
        resource_type="variable",
        resource_id=variable_id,
        outcome="success",
        reason="admin_revealed_variable",
    )

    return {"value": value}
