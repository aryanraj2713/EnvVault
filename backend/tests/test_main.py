"""Unit tests for the FastAPI app entry point (envvault.main).

Validates: Requirements 13.1, 13.5, 15.3, 16.1
"""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import envvault.main as main_module
from envvault.config import get_settings
from envvault.db import get_db_session
from envvault.main import app
from envvault.models import Base


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """Ensure get_settings() re-reads the environment for every test."""

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_healthz_is_unauthenticated_and_reports_ok():
    client = TestClient(app)

    response = client.get("/healthz")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"


def test_healthz_reports_master_key_configured_true_when_set(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MASTER_KEY", "some-configured-key-value")
    client = TestClient(app)

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "master_key_configured": True}


def test_healthz_reports_master_key_configured_false_when_unset(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("MASTER_KEY", raising=False)
    client = TestClient(app)

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "master_key_configured": False}


def test_healthz_never_exposes_master_key_value(monkeypatch: pytest.MonkeyPatch):
    secret_key_value = "super-secret-master-key-do-not-leak"
    monkeypatch.setenv("MASTER_KEY", secret_key_value)
    client = TestClient(app)

    response = client.get("/healthz")

    assert secret_key_value not in response.text


def test_all_expected_routers_are_wired():
    """Hitting each router's paths confirms it's mounted, without 404s.

    A 404 here would mean the route doesn't exist at all (not wired);
    any other status (401, 422, etc.) confirms the route exists and ran
    its own logic.
    """

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    db_session: Session = factory()

    def _override_get_db_session():
        yield db_session

    app.dependency_overrides[get_db_session] = _override_get_db_session
    try:
        client = TestClient(app)

        admin_response = client.post("/admin/api/auth/login", json={})
        assert admin_response.status_code != 404

        external_response = client.get("/api/v1/projects/x/environments/y/variables")
        assert external_response.status_code != 404
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        db_session.close()


def test_app_starts_when_admin_ui_dist_path_does_not_exist(
    monkeypatch: pytest.MonkeyPatch, tmp_path
):
    """Importing/building the app must not crash if the static dir is missing."""

    nonexistent_dir = tmp_path / "does-not-exist"
    monkeypatch.setenv("ADMIN_UI_DIST_PATH", str(nonexistent_dir))
    get_settings.cache_clear()

    reloaded_main = importlib.reload(main_module)
    try:
        client = TestClient(reloaded_main.app)
        response = client.get("/healthz")
        assert response.status_code == 200
    finally:
        get_settings.cache_clear()
        importlib.reload(main_module)


def test_static_mount_serves_index_html_at_root(monkeypatch: pytest.MonkeyPatch, tmp_path):
    """A built Admin_UI's index.html is served at `/` once mounted."""

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html>admin ui</html>")

    monkeypatch.setenv("ADMIN_UI_DIST_PATH", str(dist_dir))
    get_settings.cache_clear()

    reloaded_main = importlib.reload(main_module)
    try:
        client = TestClient(reloaded_main.app)

        root_response = client.get("/")
        assert root_response.status_code == 200
        assert "admin ui" in root_response.text
    finally:
        get_settings.cache_clear()
        importlib.reload(main_module)


def test_healthz_and_api_routes_are_not_shadowed_by_static_mount(
    monkeypatch: pytest.MonkeyPatch, tmp_path
):
    """The static catch-all must not shadow `/healthz` or API routes."""

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html>admin ui</html>")

    monkeypatch.setenv("ADMIN_UI_DIST_PATH", str(dist_dir))
    get_settings.cache_clear()

    reloaded_main = importlib.reload(main_module)
    try:
        client = TestClient(reloaded_main.app)

        healthz_response = client.get("/healthz")
        assert healthz_response.status_code == 200
        assert healthz_response.json()["status"] == "ok"

        admin_response = client.post("/admin/api/auth/login", json={})
        assert admin_response.status_code == 401
    finally:
        get_settings.cache_clear()
        importlib.reload(main_module)


def test_run_startup_checks_calls_get_engine(monkeypatch: pytest.MonkeyPatch):
    """The eager engine-selection startup check runs get_engine() once."""

    calls: list[object] = []
    original_get_engine = main_module.get_engine

    def _spy_get_engine(settings):
        calls.append(settings)
        return original_get_engine(settings)

    monkeypatch.setattr(main_module, "get_engine", _spy_get_engine)

    main_module.run_startup_checks()

    assert len(calls) == 1
