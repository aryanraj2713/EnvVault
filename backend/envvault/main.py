"""EnvVault FastAPI application entry point.

Assembles the full app: the Admin_API routers under ``/admin/api``, the
External_API router under ``/api/v1``, a static ``StaticFiles`` mount at
``/`` serving the built Admin_UI (Svelte) assets, and the fatal startup
checks (Master_Key format validation, then eager database engine
selection) that must pass before Uvicorn accepts requests (Req 13.1,
13.5, 15.3).
"""

import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from envvault.config import get_settings
from envvault.database import get_engine
from envvault.master_key import MasterKeyInvalidError, validate_master_key_at_startup
from envvault.routers.auth import router as auth_router
from envvault.routers.environments import router as environments_router
from envvault.routers.external_api import router as external_api_router
from envvault.routers.projects import router as projects_router
from envvault.routers.tokens import router as tokens_router
from envvault.routers.variables import router as variables_router

#: Default location of the built Admin_UI static assets when
#: ``ADMIN_UI_DIST_PATH`` is not set: ``backend/admin_ui/dist``, i.e. a
#: sibling ``admin_ui/dist`` directory next to the ``envvault`` package.
#: Task 23.1's Dockerfile copies the Vite build output to exactly this
#: path inside the image (``COPY --from=ui-build /ui/dist ./admin_ui/dist``
#: with ``WORKDIR /app/backend`` or equivalent), so this default resolves
#: correctly both in local dev (run from the repo root with the frontend
#: built via ``npm run build`` — note that in that layout the built
#: assets live at the repo root's ``admin_ui/dist``, not
#: ``backend/admin_ui/dist``; set ``ADMIN_UI_DIST_PATH`` explicitly for
#: that layout) and in the container.
_DEFAULT_ADMIN_UI_DIST_PATH = Path(__file__).resolve().parent.parent / "admin_ui" / "dist"


def _resolve_admin_ui_dist_path() -> Path:
    """Return the configured or default Admin_UI static assets directory."""

    settings = get_settings()
    if settings.admin_ui_dist_path:
        return Path(settings.admin_ui_dist_path)
    return _DEFAULT_ADMIN_UI_DIST_PATH


def run_startup_checks() -> None:
    """Run fatal startup validation checks before Uvicorn accepts requests.

    Runs in order:

    1. Master_Key format validation — exits the process non-zero if the
       configured Master_Key is malformed (Req 15.3). An absent
       Master_Key is not fatal (Req 4.5, 15.2).
    2. Eager database engine selection — calls `get_engine()` once so an
       unexpected database configuration problem surfaces at startup
       rather than silently on the first request. Per design.md's
       fallback behavior (Req 12.4, 12.6, 12.7), `get_engine()` itself
       never raises for a reachable-but-misconfigured remote database (it
       falls back and logs a warning instead), so this call is expected
       to always succeed in practice; it is still performed eagerly here
       purely as a startup sanity check, separate from `db.py`'s lazily
       cached session factory used per-request.
    """

    settings = get_settings()
    try:
        validate_master_key_at_startup(settings)
    except MasterKeyInvalidError as exc:
        print(f"Fatal startup error: {exc}", file=sys.stderr)
        sys.exit(1)

    get_engine(settings)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """FastAPI lifespan hook running fatal checks before requests are served.

    This ensures Master_Key format validation and database engine
    selection gate startup (Req 13.5, 15.3) regardless of how the app is
    launched (``uvicorn envvault.main:app`` or ``python -m envvault.main``).
    """

    run_startup_checks()
    yield


app = FastAPI(title="EnvVault", lifespan=lifespan)
app.include_router(auth_router, prefix="/admin/api")
app.include_router(projects_router, prefix="/admin/api")
app.include_router(environments_router, prefix="/admin/api")
app.include_router(variables_router, prefix="/admin/api")
app.include_router(tokens_router, prefix="/admin/api")
app.include_router(external_api_router, prefix="/api/v1")


@app.exception_handler(HTTPException)
async def _http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    """Render `HTTPException.detail` as the response body verbatim.

    Routers raise `HTTPException(..., detail={"message": "..."})` so the
    response body is exactly `{"message": "..."}` per design.md's Error
    Handling section, rather than FastAPI's default `{"detail": ...}`
    wrapper shape.
    """

    body = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)


@app.get("/healthz")
def healthz() -> dict[str, object]:
    """Unauthenticated health check.

    Reports basic liveness plus whether a Master_Key is configured, without
    exposing the Master_Key value itself.

    Requirements: 13.1, 16.1
    """

    settings = get_settings()
    return {
        "status": "ok",
        "master_key_configured": settings.master_key is not None,
    }


# Mounted last (and only if the directory exists) so it never shadows
# any route registered above — FastAPI matches routes/mounts in
# registration order, and a `Mount("/", StaticFiles(...))` matches every
# path as a prefix, so registering it any earlier would shadow every API
# route and `/healthz` (Req 13.1). `html=True` serves `index.html` for
# "/" and any static sub-directory request; it is not, by itself, a
# full SPA deep-link fallback (an unmatched deep path like
# "/projects/x" still 404s unless a `404.html` is also present in the
# build output) — matching design.md's specified mount exactly.
_admin_ui_dist_path = _resolve_admin_ui_dist_path()
if _admin_ui_dist_path.is_dir():
    app.mount("/", StaticFiles(directory=_admin_ui_dist_path, html=True), name="admin_ui")


if __name__ == "__main__":
    import uvicorn

    run_startup_checks()
    uvicorn.run(app, host="0.0.0.0", port=8000)
