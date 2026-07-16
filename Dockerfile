# syntax=docker/dockerfile:1
#
# Multi-stage build for EnvVault (Req 13.1).
#
# Stage 1 (ui-build) builds the Admin_UI (Svelte + Vite) static assets.
# Stage 2 (runtime) installs backend dependencies, copies the backend
# source, and copies the built UI assets to `./admin_ui/dist` — which,
# with WORKDIR /app, resolves to `/app/admin_ui/dist`. This matches
# `envvault.main._DEFAULT_ADMIN_UI_DIST_PATH`
# (`Path(__file__).resolve().parent.parent / "admin_ui" / "dist"`,
# i.e. `/app/envvault/main.py` -> parent.parent `/app` -> `/app/admin_ui/dist`)
# so the static mount works with no `ADMIN_UI_DIST_PATH` override needed.

# --- stage 1: build Admin_UI ---
FROM node:20-slim AS ui-build
WORKDIR /ui
COPY admin_ui/package.json admin_ui/package-lock.json ./
RUN npm ci
COPY admin_ui/ ./
RUN npm run build

# --- stage 2: runtime ---
FROM python:3.12-slim AS runtime
WORKDIR /app

# uv respects backend/uv.lock for reproducible, pinned dependency
# installs (the project is developed with uv locally per its lock file).
RUN pip install --no-cache-dir "uv>=0.5.0,<0.6.0"

# Install dependencies only (no project source yet) so this layer is
# cached across source-only changes.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev --no-cache

# Now copy the rest of the backend source (envvault/ package, alembic/,
# alembic.ini, README.md, etc.) and install the project itself.
COPY backend/ ./
RUN uv sync --frozen --no-dev --no-cache

# Copy the built Admin_UI static assets from stage 1. Lands at
# /app/admin_ui/dist, matching envvault.main's default resolution path.
COPY --from=ui-build /ui/dist ./admin_ui/dist

ENV TURSO_DB_PATH=/data/envvault.db
ENV PATH="/app/.venv/bin:${PATH}"

VOLUME ["/data"]
EXPOSE 8000

CMD ["uvicorn", "envvault.main:app", "--host", "0.0.0.0", "--port", "8000"]
