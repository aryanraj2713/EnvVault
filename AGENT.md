# AGENT.md

Conventions and context for anyone — human or AI — making changes to this
repository. If you're an AI coding agent, read this before editing
anything.

## What this project is

EnvVault is a self-hosted environment/secret manager: a FastAPI backend
plus a Svelte Admin_UI, packaged as a single Docker image. Full
background is in [`README.md`](./README.md) and
[`ARCHITECTURE.md`](./ARCHITECTURE.md). The original spec (requirements,
design, and correctness properties) lives in
[`.kiro/specs/envvault/`](./.kiro/specs/envvault/) and is the source of
truth for *why* things are built the way they are — check it before
changing behavior that looks arbitrary; it usually isn't.

## Repo layout

```
backend/           FastAPI backend (Python, package `envvault`)
  envvault/         application source
    routers/         Admin_API + External_API route handlers
    models.py         SQLAlchemy ORM models
    encryption.py      Fernet-based Encryption_Service
    auth_dependencies.py  require_admin
    api_auth.py          require_api_token
    audit.py             AuditLogger
    database.py          engine factory (Turso/PostgreSQL/Turso Cloud)
    config.py            typed Settings from env vars
    main.py               app assembly, static UI mount, startup checks
  alembic/          DB migrations
  tests/            pytest suite (unit, property-based via hypothesis, integration)

admin_ui/           Svelte + Vite + Tailwind frontend
  src/
    stores/           session, projects, environments, variables, tokens
    routes/           one Svelte component per page
    components/       shared UI (ConfirmDialog, Toast, etc.)
    lib/              apiClient, router, dotenvExport

Dockerfile           multi-stage build (Node → Python runtime)
docker-compose.yml    local/VPS deployment
.github/workflows/    CI (backend tests, frontend build/test, docker build)
```

## Before making a change

1. **Check the spec first.** `.kiro/specs/envvault/requirements.md` has
   the EARS-format acceptance criteria (numbered, e.g. "Requirement 5.9"),
   and `design.md` explains the implementation approach and lists 26
   correctness properties. Most non-obvious behavior in this codebase
   (e.g. why a nonexistent API_Token and an out-of-scope one return the
   identical `403`) is there because a specific requirement demands it,
   not because it was convenient to write.
2. **Match existing patterns.** Every router follows the same shape:
   Pydantic request model → validation → `get_or_404` for lookups →
   mutation → `AuditLogger.record(...)` → response. Every frontend
   store follows: a `writable` store, an async action function that
   mutates the store only on a confirmed success response, and
   propagates `ApiError` unchanged on failure. Don't introduce a
   different pattern for a new endpoint/store without a reason.
3. **Don't relax the audit/secret-handling guarantees.** `AuditLogger`'s
   public API intentionally has no parameter that could hold a raw secret
   value, token, or password — this is enforced by a test that inspects
   the method signature directly (`test_audit.py`). If you're tempted to
   add a `value` or `token` parameter to it, stop; log the id, not the
   content.

## Running things locally

Backend:

```bash
cd backend
uv sync --extra dev
uv run pytest -v
uv run uvicorn envvault.main:app --reload
```

Frontend:

```bash
cd admin_ui
npm ci
npm run test -- --run
npm run check     # svelte-check + tsc
npm run dev
```

Full stack via Docker:

```bash
MASTER_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())") \
  docker compose up --build
curl http://localhost:8080/healthz
```

## Testing expectations

- **Backend**: every new endpoint needs unit tests covering success,
  validation failure (422), not-found (404), and unauthenticated (401)
  cases at minimum, following the existing test files
  (`test_projects_router.py`, `test_variables_router.py`, etc.) as a
  template. Tests that mirror one of the design doc's 26 correctness
  properties should be written with `hypothesis` (see any `test_*` file
  with a `# Property N:` comment for the convention) — new business
  logic tied to a requirement should generally get a property test, not
  just an example test.
- **Frontend**: component tests use Vitest + `@testing-library/svelte`,
  mocking `fetch` at the network level (not the store) so the test
  exercises the real store code — see `ProjectList.test.ts` for the
  pattern. Every store action needs a success-path and a failure-path
  test (failure should never mutate the store, per the established
  convention).
- **Before considering a change done**: run the backend suite
  (`uv run pytest`), the frontend suite + type-check
  (`npm run test -- --run && npm run check`), and the frontend build
  (`npm run build`) — CI runs all three plus a Docker build on every PR.

## Security-sensitive areas — be extra careful here

- `backend/envvault/encryption.py` — the only place that should ever
  call Fernet directly.
- `backend/envvault/api_auth.py` / `auth_dependencies.py` — the
  precedence ordering (format → revocation → scope) is load-bearing for
  Requirement 5.9; don't reorder the checks without re-reading it.
- `backend/envvault/audit.py` — see "don't relax the audit/secret-handling
  guarantees" above.
- Anything touching `Variable.value_encrypted`, `APIToken.token_hash`,
  `AdminCredential.password_hash`, or `AdminSession.session_id_hash` — 
  these columns should never receive a plaintext/raw value, and no code
  path should read them back out without going through the
  corresponding hash/decrypt function.

If a change to one of these areas seems necessary, treat it as
high-risk: explain the change and the reasoning before making it, not
just after.

## Style notes

- Backend: Python 3.12, SQLAlchemy 2.0 declarative style, Pydantic
  request/response models, `uv` for dependency management (respect
  `uv.lock`).
- Frontend: Svelte 5 runes (`$state`, `$derived`, `$effect`, `$props`),
  TypeScript, Tailwind v4. No component library — plain Tailwind
  utility classes, matching the existing routes' styling.
- Commit messages / PRs: keep them scoped to one logical change; this
  repo's CI will run the full test/build matrix on every PR regardless
  of size, so there's no need to batch unrelated changes together to
  "save a CI run."
