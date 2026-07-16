"""AuditLogger: writes structured, append-only Audit_Log entries.

Per design.md's "Audit logging design" note, a single `AuditLogger` service
wraps every Admin_API mutation/reveal and every External_API/Admin_API auth
rejection. It receives *only* structured, pre-sanitized fields (`actor`,
`action`, `resource_type`, `resource_id`, `outcome`, `reason`) so that
Requirements 4.4/14.1/14.2 (no Plaintext_Value, Encrypted_Value, API_Token
full value, or Admin_Credential content ever reaches the Audit_Log) hold by
construction rather than by a runtime redaction step that could be bypassed:
this class's public API has no `value`/`plaintext`/`token`/`password`
parameter anywhere, so there is no code path a caller could use to pass a
raw secret value even by mistake.

Callers are responsible for deriving `resource_id` etc. from already-known
identifiers (Project/Environment/Variable/API_Token ids) *before* calling
`record` — never from secret material.
"""

from __future__ import annotations

from typing import Literal, get_args

from sqlalchemy.orm import Session

from envvault.models import AuditLog

#: Fixed vocabulary for `outcome`, per design.md's Audit_Log note (Req 14.4).
Outcome = Literal["success", "unauthorized", "forbidden"]

_VALID_OUTCOMES: frozenset[str] = frozenset(get_args(Outcome))


class InvalidAuditOutcome(ValueError):
    """Raised when `AuditLogger.record` is called with an `outcome` value
    outside the fixed `success | unauthorized | forbidden` vocabulary.
    """

    def __init__(self, outcome: str) -> None:
        super().__init__(
            f"Invalid audit outcome {outcome!r}; must be one of {sorted(_VALID_OUTCOMES)}"
        )


class AuditLogger:
    """Writes append-only `Audit_Log` rows via `record`.

    Requirements: 4.4, 14.1, 14.2, 14.4, 14.6, 15.5
    """

    def record(
        self,
        db_session: Session,
        *,
        actor: str,
        action: str,
        resource_type: str,
        resource_id: str,
        outcome: Outcome,
        reason: str,
    ) -> None:
        """Create and persist a single `AuditLog` row.

        `db_session` is the caller-provided SQLAlchemy session; the row is
        added and committed immediately so the audit trail is durable even
        if the caller's own transaction later rolls back.

        Note the parameter list above: `actor`, `action`, `resource_type`,
        `resource_id`, `outcome`, `reason` are the *only* accepted fields.
        There is intentionally no parameter capable of holding a raw
        Variable Value, API_Token value, or password — see module docstring.

        Raises `InvalidAuditOutcome` if `outcome` is not one of
        `"success"`, `"unauthorized"`, `"forbidden"`.
        """

        if outcome not in _VALID_OUTCOMES:
            raise InvalidAuditOutcome(outcome)

        entry = AuditLog(
            actor=actor,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            reason=reason,
        )
        db_session.add(entry)
        db_session.commit()
