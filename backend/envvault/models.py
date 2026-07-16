"""SQLAlchemy ORM models for EnvVault.

All tables use a surrogate `id` (UUID stored as TEXT, generated in
application code) as primary key so behavior is identical whether the
configured Database backend is Turso/libSQL (SQLite dialect) or
PostgreSQL, per Requirement 12.3. Timestamps are stored as UTC
`DateTime` columns.

Cascading deletes are enforced both at the ORM level
(`cascade="all, delete-orphan"`) and at the DB level (`ondelete="CASCADE"`
foreign keys) so cascades hold even for direct SQL and behave identically
across backends.

See design.md's "Data Models" section for the full ER diagram and
per-table notes this module implements.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _new_id() -> str:
    """Generate a UUID4 primary key as a TEXT value.

    Generated in application code (rather than relying on a
    backend-specific DB function) so the same value format is produced
    identically on Turso/libSQL and PostgreSQL, per Requirement 12.3.
    """
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    """Current UTC time, used as a shared default for timestamp columns."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Shared declarative base for all EnvVault ORM models."""


class Project(Base):
    """A top-level container for Environments.

    Requirements: 1.1, 1.2
    """

    __tablename__ = "project"
    __table_args__ = (UniqueConstraint("name_normalized", name="uq_project_name_normalized"),)

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_id)
    name: Mapped[str] = mapped_column(String, nullable=False)
    name_normalized: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    environments: Mapped[list["Environment"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    api_tokens: Mapped[list["APIToken"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Environment(Base):
    """A named environment (e.g. "production") scoped to a single Project.

    Requirements: 2.3, 2.4
    """

    __tablename__ = "environment"
    __table_args__ = (
        UniqueConstraint("project_id", "name_normalized", name="uq_environment_project_name_normalized"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_id)
    project_id: Mapped[str] = mapped_column(
        String, ForeignKey("project.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    name_normalized: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    project: Mapped[Project] = relationship(back_populates="environments")
    variables: Mapped[list["Variable"]] = relationship(
        back_populates="environment",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    api_tokens: Mapped[list["APIToken"]] = relationship(
        back_populates="environment",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Variable(Base):
    """A Key/Value pair scoped to a single Environment.

    Stores either `value_plaintext` or `value_encrypted`, never both,
    enforced by the CHECK constraint below (Requirement 4.2).

    Requirements: 3.2, 4.2
    """

    __tablename__ = "variable"
    __table_args__ = (
        UniqueConstraint("environment_id", "key", name="uq_variable_environment_key"),
        CheckConstraint(
            "(secret_flag = 0 AND value_encrypted IS NULL AND value_plaintext IS NOT NULL) "
            "OR (secret_flag = 1 AND value_plaintext IS NULL AND value_encrypted IS NOT NULL)",
            name="ck_variable_plaintext_xor_encrypted",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_id)
    environment_id: Mapped[str] = mapped_column(
        String, ForeignKey("environment.id", ondelete="CASCADE"), nullable=False
    )
    key: Mapped[str] = mapped_column(String, nullable=False)
    value_plaintext: Mapped[str | None] = mapped_column(String, nullable=True)
    value_encrypted: Mapped[str | None] = mapped_column(String, nullable=True)
    secret_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    environment: Mapped[Environment] = relationship(back_populates="variables")


class APIToken(Base):
    """A CI/CD credential scoped to a Project (project-wide) or a single
    Project-Environment pair (environment-specific, when `environment_id`
    is set).

    Only the SHA-256 hash of the full token value is persisted; the
    plaintext value is shown once at creation time and never stored.

    Requirements: 7.2, 7.3
    """

    __tablename__ = "api_token"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_id)
    project_id: Mapped[str] = mapped_column(
        String, ForeignKey("project.id", ondelete="CASCADE"), nullable=False
    )
    environment_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("environment.id", ondelete="CASCADE"), nullable=True
    )
    token_hash: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    token_prefix: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped[Project] = relationship(back_populates="api_tokens")
    environment: Mapped[Environment | None] = relationship(back_populates="api_tokens")


class AdminCredential(Base):
    """A human administrator's login credential.

    Only a salted password hash is stored; no plaintext password column
    exists.

    Requirements: 6.3
    """

    __tablename__ = "admin_credential"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_id)
    username: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    sessions: Mapped[list["AdminSession"]] = relationship(
        back_populates="admin_credential",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    tokens: Mapped[list["AdminToken"]] = relationship(
        back_populates="admin_credential",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class AdminSession(Base):
    """A browser login session for an Admin_Credential.

    The session id is hashed at rest; the opaque value is only known to
    the client via the `envvault_session` cookie.
    """

    __tablename__ = "admin_session"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_id)
    admin_credential_id: Mapped[str] = mapped_column(
        String, ForeignKey("admin_credential.id", ondelete="CASCADE"), nullable=False
    )
    session_id_hash: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    last_authenticated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    admin_credential: Mapped[AdminCredential] = relationship(back_populates="sessions")


class AdminToken(Base):
    """A long-lived scripted-access credential for the Admin_API, distinct
    from an API_Token (which authenticates the External_API instead).
    """

    __tablename__ = "admin_token"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_id)
    admin_credential_id: Mapped[str] = mapped_column(
        String, ForeignKey("admin_credential.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    admin_credential: Mapped[AdminCredential] = relationship(back_populates="tokens")


class AuditLog(Base):
    """Append-only record of administrative and access actions.

    Intentionally has no foreign key constraints so an entry survives
    deletion of the resource it references, and no column capable of
    holding Plaintext_Value, Encrypted_Value, API_Token full value, or
    Admin_Credential content.

    Requirements: 12.3 (identical schema across backends, no exception
    for this table)
    """

    __tablename__ = "audit_log"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_new_id)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    actor: Mapped[str] = mapped_column(String, nullable=False)
    action: Mapped[str] = mapped_column(String, nullable=False)
    resource_type: Mapped[str] = mapped_column(String, nullable=False)
    resource_id: Mapped[str] = mapped_column(String, nullable=False)
    outcome: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str] = mapped_column(String, nullable=False)
