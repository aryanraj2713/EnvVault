"""Unit tests for the SQLAlchemy ORM models in `envvault.models`.

Uses an in-memory SQLite engine with foreign key enforcement turned on
(SQLite does not enforce `ON DELETE CASCADE` or `CHECK` constraints by
default without `PRAGMA foreign_keys=ON`) to verify:

- Uniqueness constraints (`name_normalized`) are enforced.
- The Variable plaintext/encrypted CHECK constraint rejects invalid
  combinations.
- `ON DELETE CASCADE` foreign keys cascade deletes from Project down
  through Environment, Variable, and API_Token.
"""

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from envvault.models import APIToken, Base, Environment, Project, Variable


@pytest.fixture()
def engine():
    engine = create_engine("sqlite+pysqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


@pytest.fixture()
def session(engine):
    with Session(engine) as session:
        yield session


def test_project_name_normalized_uniqueness_enforced(session):
    session.add(Project(name="Acme", name_normalized="acme"))
    session.commit()

    session.add(Project(name="ACME", name_normalized="acme"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_environment_name_normalized_uniqueness_scoped_per_project(session):
    project_a = Project(name="Acme", name_normalized="acme")
    project_b = Project(name="Globex", name_normalized="globex")
    session.add_all([project_a, project_b])
    session.commit()

    session.add(Environment(project_id=project_a.id, name="prod", name_normalized="prod"))
    session.commit()

    # Same normalized name in a different Project is allowed.
    session.add(Environment(project_id=project_b.id, name="PROD", name_normalized="prod"))
    session.commit()

    # Duplicate normalized name within the same Project is rejected.
    session.add(Environment(project_id=project_a.id, name="PROD", name_normalized="prod"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_variable_check_constraint_rejects_plaintext_with_secret_flag_true(session):
    project = Project(name="Acme", name_normalized="acme")
    session.add(project)
    session.commit()
    environment = Environment(project_id=project.id, name="prod", name_normalized="prod")
    session.add(environment)
    session.commit()

    session.add(
        Variable(
            environment_id=environment.id,
            key="API_KEY",
            value_plaintext="leaked",
            value_encrypted=None,
            secret_flag=True,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()


def test_variable_check_constraint_rejects_encrypted_with_secret_flag_false(session):
    project = Project(name="Acme", name_normalized="acme")
    session.add(project)
    session.commit()
    environment = Environment(project_id=project.id, name="prod", name_normalized="prod")
    session.add(environment)
    session.commit()

    session.add(
        Variable(
            environment_id=environment.id,
            key="API_KEY",
            value_plaintext=None,
            value_encrypted="ciphertext",
            secret_flag=False,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()


def test_variable_check_constraint_accepts_valid_plaintext_and_encrypted_rows(session):
    project = Project(name="Acme", name_normalized="acme")
    session.add(project)
    session.commit()
    environment = Environment(project_id=project.id, name="prod", name_normalized="prod")
    session.add(environment)
    session.commit()

    session.add_all(
        [
            Variable(
                environment_id=environment.id,
                key="PLAIN",
                value_plaintext="visible",
                value_encrypted=None,
                secret_flag=False,
            ),
            Variable(
                environment_id=environment.id,
                key="SECRET",
                value_plaintext=None,
                value_encrypted="ciphertext",
                secret_flag=True,
            ),
        ]
    )
    session.commit()

    assert session.scalar(select(Variable).filter_by(key="PLAIN")) is not None
    assert session.scalar(select(Variable).filter_by(key="SECRET")) is not None


def test_variable_key_uniqueness_scoped_per_environment(session):
    project = Project(name="Acme", name_normalized="acme")
    session.add(project)
    session.commit()
    environment = Environment(project_id=project.id, name="prod", name_normalized="prod")
    session.add(environment)
    session.commit()

    session.add(
        Variable(
            environment_id=environment.id,
            key="API_KEY",
            value_plaintext="value",
            value_encrypted=None,
            secret_flag=False,
        )
    )
    session.commit()

    session.add(
        Variable(
            environment_id=environment.id,
            key="API_KEY",
            value_plaintext="other",
            value_encrypted=None,
            secret_flag=False,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()


def test_deleting_project_cascades_to_environments_variables_and_tokens(session):
    project = Project(name="Acme", name_normalized="acme")
    session.add(project)
    session.commit()

    environment = Environment(project_id=project.id, name="prod", name_normalized="prod")
    session.add(environment)
    session.commit()

    variable = Variable(
        environment_id=environment.id,
        key="API_KEY",
        value_plaintext="value",
        value_encrypted=None,
        secret_flag=False,
    )
    project_token = APIToken(
        project_id=project.id,
        environment_id=None,
        token_hash="hash-project-scoped",
        token_prefix="evt_aaaa",
    )
    env_token = APIToken(
        project_id=project.id,
        environment_id=environment.id,
        token_hash="hash-env-scoped",
        token_prefix="evt_bbbb",
    )
    session.add_all([variable, project_token, env_token])
    session.commit()

    project_id = project.id
    environment_id = environment.id
    variable_id = variable.id
    project_token_id = project_token.id
    env_token_id = env_token.id

    session.delete(project)
    session.commit()

    assert session.get(Project, project_id) is None
    assert session.get(Environment, environment_id) is None
    assert session.get(Variable, variable_id) is None
    assert session.get(APIToken, project_token_id) is None
    assert session.get(APIToken, env_token_id) is None


def test_deleting_environment_cascades_to_variables_and_scoped_tokens_only(session):
    project = Project(name="Acme", name_normalized="acme")
    session.add(project)
    session.commit()

    environment = Environment(project_id=project.id, name="prod", name_normalized="prod")
    session.add(environment)
    session.commit()

    variable = Variable(
        environment_id=environment.id,
        key="API_KEY",
        value_plaintext="value",
        value_encrypted=None,
        secret_flag=False,
    )
    project_token = APIToken(
        project_id=project.id,
        environment_id=None,
        token_hash="hash-project-scoped",
        token_prefix="evt_aaaa",
    )
    env_token = APIToken(
        project_id=project.id,
        environment_id=environment.id,
        token_hash="hash-env-scoped",
        token_prefix="evt_bbbb",
    )
    session.add_all([variable, project_token, env_token])
    session.commit()

    environment_id = environment.id
    variable_id = variable.id
    project_token_id = project_token.id
    env_token_id = env_token.id

    session.delete(environment)
    session.commit()

    assert session.get(Environment, environment_id) is None
    assert session.get(Variable, variable_id) is None
    assert session.get(APIToken, env_token_id) is None
    # Project-scoped token (environment_id NULL) is unaffected by an
    # Environment delete since it isn't FK-linked to that Environment.
    assert session.get(APIToken, project_token_id) is not None
