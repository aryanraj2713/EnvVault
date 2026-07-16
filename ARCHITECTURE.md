# Architecture

This document describes how EnvVault is put together: the runtime
topology, the two API surfaces, the data model, and the key design
decisions behind them. For the full requirements/design rationale this
was built from, see [`.kiro/specs/envvault/design.md`](./.kiro/specs/envvault/design.md).

## Overview

EnvVault is a single Backend_API process (FastAPI) that serves two
authentication-distinct API surfaces:

- **External_API** (`/api/v1/*`) — token-authenticated, read-only, for
  CI/CD pipelines and applications.
- **Admin_API** (`/admin/api/*`) — session/token-authenticated, full CRUD,
  for human administrators via the Admin_UI.

Both are backed by a pluggable database (local embedded Turso by default,
PostgreSQL or Turso Cloud as configured alternatives) and an
Encryption_Service that encrypts secret values at rest using a Master_Key
supplied only via a server-side environment variable.

The Admin_UI (Svelte + Vite) is built to static assets and served directly
by the Backend_API — there is no separate frontend server, and no CORS
configuration is needed since the UI and API share an origin. The whole
system ships as a single Docker image.

```
┌─────────────────────────────────────────────────────────┐
│                     Docker Container                     │
│  ┌─────────────────────────────────────────────────────┐ │
│  │           Backend_API (FastAPI, Uvicorn)             │ │
│  │                                                       │ │
│  │   Auth Middleware Layer                               │ │
│  │     ├─ require_api_token  → External_API router      │ │
│  │     └─ require_admin      → Admin_API router          │ │
│  │                                                       │ │
│  │   Static file mount (/) → built Admin_UI assets       │ │
│  │                                                       │ │
│  │   Encryption_Service (Fernet) ← MASTER_KEY env var    │ │
│  │   Audit Logger                                        │ │
│  │   Database Abstraction (SQLAlchemy Engine + Session)  │ │
│  └───────────────────────┬───────────────────────────────┘ │
│                          │                                 │
│              ┌───────────┼────────────────┐                │
│              ▼           ▼                ▼                │
│      Local Turso file  PostgreSQL    Turso Cloud (sync)     │
│      (/data volume)    (if DATABASE_URL) (if TURSO_* vars)  │
└─────────────────────────────────────────────────────────┘
        ▲                                    ▲
        │ Bearer API_Token                   │ Session cookie / Admin_Token
   CI_Client                            Admin_User (browser)
  (pipeline / app)                        via Admin_UI
```

## Why this stack

- **FastAPI** — async-capable, low memory footprint, and Pydantic gives
  declarative request validation for the many format/length constraints
  in the spec (project/environment/variable naming rules). Dependency
  injection is a natural fit for two distinct, never-mixed auth schemes.
- **SQLAlchemy 2.0** — one set of declarative ORM models targets both the
  SQLite-family dialect (local Turso file / Turso Cloud sync) and
  PostgreSQL without code changes, which is what makes identical
  schema/behavior across backends possible.
- **Fernet (`cryptography` package)** — authenticated symmetric encryption
  with a simple, well-audited API. A malformed key is rejected at
  startup; a wrong key at decrypt time raises `InvalidToken`, which is
  translated into a generic decryption-failure error rather than leaking
  internal detail.
- **Svelte + Vite + Tailwind** — Svelte compiles to minimal vanilla JS
  with no runtime framework overhead, keeping the initial bundle small
  (~76KB uncompressed as built, well under the 500KB target). Tailwind
  purges unused classes at build time.

## Authentication: two independent schemes

EnvVault deliberately keeps CI/CD credentials and human credentials
completely separate — they are different tables, different tokens, and
different dependency functions, never cross-checked against each other.

### `require_api_token` (External_API)

Guards every `/api/v1/*` route. Runs three checks in strict precedence
order, each short-circuiting so only the highest-precedence applicable
error is ever returned:

1. **Format check** — the presented `Authorization: Bearer <token>` must
   match the fixed generated shape (`evt_` prefix + 43 URL-safe base64
   characters). Missing or malformed → `401`, before any database lookup.
2. **Revocation check** — hash the token, look it up. Found but
   `revoked_at` set → `401`.
3. **Scope check** — token not found at all, or found but its
   `project_id`/`environment_id` doesn't cover the requested path, or the
   named Project/Environment doesn't exist → `403`, identically in every
   sub-case. This is intentional: the response never reveals whether a
   resource exists or whether the token itself exists, only that access
   is not authorized.

### `require_admin` (Admin_API)

Guards every `/admin/api/*` route (except `/auth/login`). Accepts either:

- An `envvault_session` cookie (opaque random value; only its hash is
  persisted), valid if not revoked and not past
  `last_authenticated_at + ADMIN_SESSION_TTL_SECONDS` (default 24h), or
- An `Authorization: Bearer <admin_token>` header (a long-lived,
  script-friendly credential, distinct from an API_Token), valid if not
  revoked.

Either credential being valid is sufficient. Login failures (unknown
username, wrong password, or malformed input) all return the identical
`401 {"message": "Invalid credentials"}` — the response never indicates
which sub-condition failed or whether the username exists.

## Data model

All tables use an application-generated UUID (stored as `TEXT`) as
primary key, so the same value format is produced identically regardless
of which database backend is active.

```
Project ──1:N── Environment ──1:N── Variable
   │                  │
   └──1:N── API_Token ─┘   (environment_id NULL = project-wide scope)

AdminCredential ──1:N── AdminSession
       └──────────1:N── AdminToken

AuditLog   (append-only, no foreign keys — survives deletion of what it references)
```

Notable constraints, enforced at the database level as a backstop to
application-level validation (so they hold even against direct SQL, and
identically across backends):

- `Project.name_normalized` (unique) and `Environment.name_normalized`
  (unique per `project_id`) give case-insensitive, trim-insensitive name
  uniqueness.
- `Variable` has a `CHECK` constraint enforcing that exactly one of
  `value_plaintext` / `value_encrypted` is set, tied to `secret_flag` —
  this is what makes "a secret's plaintext is never persisted" true by
  schema design rather than by convention.
- `APIToken.token_hash` and `AdminCredential.password_hash` /
  `AdminSession.session_id_hash` / `AdminToken.token_hash` store only
  hashes. The plaintext token/password value is never written to the
  database at all — not encrypted, simply never stored — so returning it
  "only once" is structural, not a policy the code has to remember to
  follow.
- Cascading deletes (`ON DELETE CASCADE` + matching ORM
  `cascade="all, delete-orphan"`) mean deleting a Project removes its
  Environments, Variables, and every API_Token scoped to it or to any of
  its Environments; deleting an Environment removes its Variables and its
  own scoped tokens, leaving Project-wide tokens and sibling Environments
  untouched.

## Database configuration and fallback

Resolved once at startup, in fixed precedence order:

1. `DATABASE_URL` set and reachable → **PostgreSQL**.
2. Else `TURSO_DATABASE_URL` + `TURSO_AUTH_TOKEN` both set and reachable
   → **Turso Cloud** (synced embedded replica).
3. Else exactly one of the two Turso Cloud vars set → warning, fall back.
4. Else → **local embedded Turso file** at `TURSO_DB_PATH` (default
   `/data/envvault.db`) — the zero-config default.

Any unreachable remote target at startup falls back to the local file
with a logged warning rather than refusing to start. The same Alembic
migration set and ORM models apply to every backend, so schema and API
response content are identical regardless of which one is active.

## Secret encryption

- `EncryptionService` wraps Fernet. It's constructed once per request
  from `MASTER_KEY` (cheap — the underlying Fernet instance is lazily
  built and cached internally).
- **Absent Master_Key**: the app starts, logs a warning, and only rejects
  requests that actually need to encrypt/decrypt a secret (a `503`).
- **Malformed Master_Key** (wrong length/encoding): the app refuses to
  start at all.
- **Wrong Master_Key at decrypt time** (e.g. after a botched rotation):
  the specific error (`cryptography.fernet.InvalidToken`) is caught and
  replaced with a generic "unable to decrypt" error — the ciphertext and
  the original exception are never exposed.
- The Master_Key itself is never logged, returned via any API response,
  or accepted through the Admin_API/Admin_UI — it only ever comes from
  the process environment.

## Audit logging

A single `AuditLogger.record(...)` call site is used everywhere audit
entries are written — from every Admin_API create/update/delete/reveal
success, and from every auth rejection in both `require_admin` and
`require_api_token`. Its signature only accepts structured fields
(`actor`, `action`, `resource_type`, `resource_id`, `outcome`, `reason`);
there is no parameter through which a raw secret value, token, or
password could be passed, even by mistake. This is checked directly in
tests via `inspect.signature`, not just by convention.

## Frontend structure

```
admin_ui/src/
  stores/       session, projects, environments, variables, tokens
  routes/       Login, ProjectList, ProjectDetail, EnvironmentDetail, TokenList
  components/   ConfirmDialog, VariableRow, OneTimeTokenDisplay, Toast
  lib/          apiClient (fetch wrapper), router (hash-based), dotenvExport
```

- **Secret reveal/mask**: a Variable's decrypted value only ever exists
  client-side in the `revealedValues` store (an in-memory `Map`, never
  persisted). Loading or reloading the Variable list, or switching
  Environment/Project, always resets this map — re-masking is a side
  effect of that reset, not separate logic that has to be remembered.
- **One-time token display**: the full API_Token value returned by
  `createToken` is passed as a transient prop to `OneTimeTokenDisplay`
  and is never written into the `tokens` store, which only ever holds
  prefix + metadata. Once the component is dismissed, nothing in the app
  retains the value.
- **Routing**: a small hand-rolled hash router (`#/projects/123`) instead
  of a routing library, to keep the bundle small and avoid needing a
  server-side SPA fallback route (the Backend_API's static mount only
  needs to serve `index.html` at `/`).

## Deployment

A multi-stage Dockerfile builds the Admin_UI (Node stage) and the backend
(Python stage) into a single image; `docker-compose.yml` wires up a
persistent volume for the local database file and the required
`MASTER_KEY` environment variable. See [`SELF-HOST.md`](./SELF-HOST.md)
for the full deployment walkthrough.

## Where to look for more detail

- [`.kiro/specs/envvault/requirements.md`](./.kiro/specs/envvault/requirements.md) — the full EARS-format acceptance criteria this system was built against.
- [`.kiro/specs/envvault/design.md`](./.kiro/specs/envvault/design.md) — the original design document, including the full correctness-properties list used for property-based testing.
- [`AGENT.md`](./AGENT.md) — conventions and workflow for working in this codebase (human or AI).
