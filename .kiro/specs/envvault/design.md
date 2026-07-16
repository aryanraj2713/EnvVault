# Design Document

## Overview

EnvVault is a self-hosted environment/secret manager composed of a single Backend_API process (FastAPI) that serves two authentication-distinct API surfaces — the External_API (token-authenticated, read-only, for CI/CD) and the Admin_API (session/token-authenticated, full CRUD, for human administrators) — backed by a pluggable Database (Turso embedded by default, PostgreSQL or Turso Cloud as configured alternatives) and an Encryption_Service that encrypts Secret_Variable values at rest using a Master_Key supplied only via server-side environment variable. A Svelte + Vite Admin_UI is built to static assets and served directly by the Backend_API, so the whole system ships as a single Docker image.

Design goals driven directly by requirements:
- One process, one container, minimal footprint (Req 16): ready in <5s, <256MB idle RAM, <500KB initial JS bundle.
- Database-agnostic behavior: identical schema/response content on Turso or PostgreSQL (Req 12.3).
- Secrets never touch logs, audit trail, or unauthorized responses (Req 4, 14, 15).
- Strict separation of CI/CD credentials (API_Token) from human credentials (Admin_Session/Admin_Token) (Req 6, 7).

## Architecture

```mermaid
graph TB
    subgraph Container["Docker Container"]
        subgraph Backend["Backend_API (FastAPI, Uvicorn)"]
            MW[Auth Middleware Layer]
            EAPI["External_API Router\n/api/v1/*"]
            AAPI["Admin_API Router\n/admin/api/*"]
            STATIC["Static File Router\n(built Admin_UI assets)"]
            ENC["Encryption_Service\n(Fernet)"]
            AUDIT["Audit Logger"]
            DBABS["Database Abstraction\n(SQLAlchemy Engine + Session)"]
        end
        VOL[("Persistent Volume\n/data/envvault.db")]
    end

    CI["CI_Client\n(pipeline / app)"] -->|"Bearer API_Token"| MW
    ADMIN["Admin_User Browser\n(Admin_UI)"] -->|"Session cookie / Admin_Token"| MW
    MW --> EAPI
    MW --> AAPI
    ADMIN -->|"GET /"| STATIC

    EAPI --> ENC
    AAPI --> ENC
    EAPI --> AUDIT
    AAPI --> AUDIT
    ENC --> DBABS
    AAPI --> DBABS
    EAPI --> DBABS
    AUDIT --> DBABS

    DBABS -->|"default"| TURSO_LOCAL["Turso embedded\n(libSQL file)"]
    DBABS -->|"PG configured"| PG[("PostgreSQL")]
    DBABS -->|"Turso Cloud configured"| TURSO_CLOUD[("Turso Cloud\n(sync)")]
    TURSO_LOCAL --- VOL

    MASTER_KEY["MASTER_KEY env var"] --> ENC
```

### Process and Deployment Topology

- Single OS process runs Uvicorn hosting the FastAPI app. There is no separate frontend server — the Vite production build's static files (`dist/`) are copied into the image and served by a FastAPI `StaticFiles` mount at `/`, while all API routes live under `/api/v1` (External_API) and `/admin/api` (Admin_API). This keeps the footprint low and avoids CORS entirely since UI and API share an origin.
- The Database Abstraction selects a SQLAlchemy engine at startup based on configuration precedence (see "Database Configuration" below) and exposes the same ORM models regardless of backend, satisfying Req 12.3's identical-schema requirement.
- The Encryption_Service is a stateless component instantiated once at startup from `MASTER_KEY`; it is invoked by both API routers whenever a Secret_Variable value must be written or read in plaintext.

### Why FastAPI + SQLAlchemy + Fernet + Svelte

- **FastAPI**: async-capable, low memory footprint, built-in OpenAPI/validation via Pydantic reduces hand-written validation code for the many format/length constraints in Req 1-3, and dependency-injection is a natural fit for the two distinct auth schemes (External_API vs Admin_API).
- **SQLAlchemy (2.0 style, ORM + Core)**: a single set of declarative models can target SQLite/libSQL and PostgreSQL dialects without code changes, which is required for Req 12.3. The `sqlalchemy-libsql` dialect (`sqlite+libsql://`) supports both a local embedded file and an embedded-replica sync mode against Turso Cloud via `sync_url`/`auth_token` connect args, which maps directly onto Req 12.1/12.5 [Turso SQLAlchemy guide](https://docs.turso.tech/sdk/python/orm/sqlalchemy). PostgreSQL uses the standard `postgresql+psycopg://` dialect.
- **Fernet (`cryptography` package)**: authenticated symmetric encryption (AES-128-CBC + HMAC) with a simple, well-audited API — `Fernet(key).encrypt(bytes)`/`.decrypt(bytes)`. A Fernet key is a 32-byte value, url-safe base64 encoded (44 ASCII characters); the library raises `InvalidToken` when the key does not match, which cleanly implements the decrypt-failure behavior in Req 4.7 and 15.4 [cryptography.io Fernet docs](https://cryptography.io/en/latest/fernet/). Rejecting a malformed key at startup (Req 15.3) is a matter of validating the env var decodes to 32 bytes before constructing `Fernet`.
- **Svelte + Vite + Tailwind**: Svelte compiles to minimal vanilla JS with no runtime framework overhead, which is the most direct path to the <500KB initial bundle target (Req 16.3); Vite produces the static build consumed by the Dockerfile. Tailwind keeps CSS small via purging unused classes.

## Components and Interfaces

### Backend_API

Top-level FastAPI app wiring:

```
app = FastAPI()
app.include_router(external_api_router, prefix="/api/v1")
app.include_router(admin_api_router, prefix="/admin/api")
app.mount("/", StaticFiles(directory="admin_ui/dist", html=True))
```

Two independent auth dependencies are injected per-router (never mixed):

- `require_api_token` — used by every External_API route.
- `require_admin` — used by every Admin_API route; accepts either an Admin_Session cookie or an `Authorization: Bearer <Admin_Token>` header.

### Auth Middleware Design

**External_API auth (`require_api_token`)**

1. Extract token from `Authorization: Bearer <token>`. Missing header or a token that does not match the fixed generated format (`evt_` prefix + 43 url-safe base64 chars, see API_Token model) → **401 unauthorized**, immediately, before any DB lookup. This implements Req 5.2's "apply this same format validation identically to every endpoint" — format validation is a pure function executed in the dependency, not per-route.
2. Hash the presented token (see API_Token storage) and look it up. Not found → treat identically to "revoked" is not correct per spec; not-found must not leak existence, so **not found is folded into the scope-check outcome (403)** per Req 5.3, while **revoked is 401** per Req 5.4. Concretely:
   - Token hash not found in DB at all → **403 forbidden** (same response as a token that exists but doesn't cover the requested Project/Environment) — this satisfies Req 5.3's "respond identically... whether or not the Project or Environment exists" by also not distinguishing "token doesn't exist" from "token doesn't cover this scope." Both are scope/authorization failures from the caller's perspective, never a format problem.
   - Token found but `revoked_at IS NOT NULL` → **401 unauthorized**.
   - Token found, not revoked, but its `project_id`/`environment_id` scope does not cover the requested path → **403 forbidden**.
3. Precedence order enforced by construction (Req 5.9): format check (step 1) always runs first and returns 401 before any DB query executes; revocation check (step 2b) runs before the scope check (step 2c). Because each check short-circuits (`return`/`raise` immediately), only the highest-precedence applicable error is ever returned — the ordering is structural, not a post-hoc priority table.

**Admin_API auth (`require_admin`)**

1. Read `envvault_session` cookie (opaque random session id, HttpOnly, SameSite=Lax, Secure when behind HTTPS) or `Authorization: Bearer <admin_token>` header.
2. Session path: look up `Admin_Session` row by session id hash. Valid only if `revoked_at IS NULL` and `now < last_authenticated_at + expiry` (default 24h, configurable via `ADMIN_SESSION_TTL_SECONDS`). Expired/invalid → 401, and the Admin_UI redirects to login.
3. Admin_Token path (a long-lived Admin_API credential, distinct from API_Token, intended for scripted admin access): looked up the same way as API_Token but against the `admin_token` table; valid if not revoked.
4. Either credential being valid is sufficient (Req 6.4) — the dependency returns as soon as either check succeeds.

### External_API Endpoints

| Method | Path | Purpose | Requirements |
|---|---|---|---|
| GET | `/api/v1/projects/{project}/environments/{environment}/variables` | List all Variables (decrypted), or `[]` if none | 5.1 |
| GET | `/api/v1/projects/{project}/environments/{environment}/variables/{key}` | Fetch single Variable by exact Key | 5.5, 5.6 |
| GET | `/api/v1/projects/{project}/environments/{environment}/export` | Dotenv_Export, `Content-Type: text/plain` | 5.7 |

`{project}`/`{environment}` are matched by name (not internal id) so CI_Clients don't need to know surrogate ids; a name that doesn't resolve is treated as "does not exist," which per Req 5.3 collapses into the same 403 as an out-of-scope token.

### Admin_API Endpoints

| Method | Path | Purpose | Requirements |
|---|---|---|---|
| POST | `/admin/api/auth/login` | username/password → Admin_Session | 6.1, 6.2 |
| POST | `/admin/api/auth/logout` | invalidate Admin_Session | 6.5 |
| GET | `/admin/api/projects` | list Projects + env counts, created_at asc | 1.5 |
| POST | `/admin/api/projects` | create Project | 1.1-1.3 |
| DELETE | `/admin/api/projects/{id}` | delete Project (cascade); body `{"confirm": true}` required | 1.4, 1.6, 8.5 |
| GET | `/admin/api/projects/{id}/environments` | list Environments | 2.8 |
| POST | `/admin/api/projects/{id}/environments` | create Environment | 2.1-2.5 |
| DELETE | `/admin/api/environments/{id}` | delete Environment (cascade, invalidate tokens); requires `confirm` | 2.6, 2.7, 8.5 |
| GET | `/admin/api/environments/{id}/variables` | list Variables (secrets masked/omitted) | 3.7 |
| POST | `/admin/api/environments/{id}/variables` | create Variable | 3.1-3.3 |
| PUT | `/admin/api/variables/{id}` | update Value/Secret_Flag (not Key) | 3.3-3.5, 4.8, 4.9 |
| DELETE | `/admin/api/variables/{id}` | delete Variable | 3.6, 3.9 |
| POST | `/admin/api/variables/{id}/reveal` | decrypt & return single Plaintext_Value | 3.8 |
| GET | `/admin/api/variables/{id}/copy` | decrypted Value for clipboard copy (any Secret_Flag) | 10.1 |
| GET | `/admin/api/environments/{id}/export` | Dotenv_Export, decrypted | 10.2 |
| POST | `/admin/api/projects/{id}/tokens` | create API_Token, returns full value once | 7.1-7.4 |
| GET | `/admin/api/projects/{id}/tokens` | list tokens (no full value) | 7.7 |
| POST | `/admin/api/tokens/{id}/revoke` | revoke API_Token | 7.8, 7.9 |

All mutating Admin_API responses that fail validation return `{"field": "<name>", "message": "<description>"}`-shaped errors so the Admin_UI can attach the message to the right form field (Req 8.2, 9.6, 11.8).

## Data Models

All tables use a surrogate `id` (UUID stored as TEXT, generated in application code so it is identical across Turso/PostgreSQL) as primary key, plus `created_at`/`updated_at` UTC timestamps.

```mermaid
erDiagram
    PROJECT ||--o{ ENVIRONMENT : contains
    ENVIRONMENT ||--o{ VARIABLE : contains
    PROJECT ||--o{ API_TOKEN : "scoped to (project-wide)"
    ENVIRONMENT ||--o{ API_TOKEN : "scoped to (env-specific)"
    ADMIN_CREDENTIAL ||--o{ ADMIN_SESSION : authenticates
    ADMIN_CREDENTIAL ||--o{ ADMIN_TOKEN : issues

    PROJECT {
        text id PK
        text name
        text name_normalized
        datetime created_at
    }
    ENVIRONMENT {
        text id PK
        text project_id FK
        text name
        text name_normalized
        datetime created_at
    }
    VARIABLE {
        text id PK
        text environment_id FK
        text key
        text value_plaintext
        text value_encrypted
        boolean secret_flag
        datetime created_at
        datetime updated_at
    }
    API_TOKEN {
        text id PK
        text project_id FK
        text environment_id FK
        text token_hash
        text token_prefix
        datetime created_at
        datetime revoked_at
    }
    ADMIN_CREDENTIAL {
        text id PK
        text username
        text password_hash
        datetime created_at
    }
    ADMIN_SESSION {
        text id PK
        text admin_credential_id FK
        text session_id_hash
        datetime last_authenticated_at
        datetime revoked_at
    }
    ADMIN_TOKEN {
        text id PK
        text admin_credential_id FK
        text token_hash
        datetime created_at
        datetime revoked_at
    }
    AUDIT_LOG {
        text id PK
        datetime timestamp
        text actor
        text action
        text resource_type
        text resource_id
        text outcome
        text reason
    }
```

Notes on fields and constraints:

- `Project.name_normalized` / `Environment.name_normalized`: lowercased, trimmed copy of `name`, with a `UNIQUE` constraint (`name_normalized` alone for Project; `(project_id, name_normalized)` for Environment). This gives case-insensitive, trim-insensitive uniqueness (Req 1.1-1.2, 2.3-2.4) enforced at the DB level as a defense-in-depth backstop to application-level validation.
- `Variable.key` has a `UNIQUE (environment_id, key)` constraint using an exact byte-for-byte comparison (Req 3.2) — SQLite/libSQL and PostgreSQL text comparison are both byte-wise by default for a `TEXT`/`VARCHAR` column with the standard (`BINARY`-equivalent) collation, so no explicit collation is required for either backend to satisfy Req 12.3's identical-behavior requirement.
- `Variable` stores **either** `value_plaintext` **or** `value_encrypted`, never both — enforced by a `CHECK` constraint `(secret_flag = 0 AND value_encrypted IS NULL AND value_plaintext IS NOT NULL) OR (secret_flag = 1 AND value_plaintext IS NULL AND value_encrypted IS NOT NULL)`. This is the schema-level guarantee behind Req 4.2 ("Database SHALL NOT persist a Plaintext_Value for any Variable whose Secret_Flag is true").
- `API_TOKEN.token_hash`: the full token value is generated once, shown once, and only its SHA-256 hash is persisted (mirrors the Admin_Credential pattern) — this is what makes Req 7.6 ("SHALL NOT return... full value in any subsequent request") true by construction rather than by convention: the plaintext simply does not exist in the Database after creation. `token_prefix` (first 8 chars) is stored unhashed so the Admin_UI list view can show a recognizable identifier (e.g. `evt_a1b2...`) without exposing the secret.
- `API_TOKEN.environment_id` is nullable: `NULL` means Project-wide scope (Req 7.1); non-null means the single Project-Environment pair (Req 7.2). A `CHECK`/application-level rule enforces `project_id IS NOT NULL` always (Req 7.3).
- `ADMIN_CREDENTIAL.password_hash`: bcrypt/argon2 salted hash (Req 6.3); no plaintext column exists.
- `AUDIT_LOG`: append-only, no foreign keys enforced (so it survives deletion of the resource it references) — `resource_id` is a plain string snapshot of the Project/Environment/Variable id at the time of the event, and the table has no column capable of holding a Plaintext_Value, Encrypted_Value, API_Token full value, or Admin_Credential (Req 14.1, 14.2). `outcome` is `success | unauthorized | forbidden`; `reason` is a short fixed-vocabulary string, never free-form content derived from secret material.

### Cascading Delete Behavior

Implemented via SQLAlchemy `relationship(..., cascade="all, delete-orphan")` plus matching DB-level `ON DELETE CASCADE` foreign keys (so cascades hold even for direct SQL, and behave identically on Turso and PostgreSQL):

- Delete Project → cascades to its Environments → cascades to their Variables, and cascades to all API_Tokens scoped to the Project or to any of its Environments (Req 1.4).
- Delete Environment → cascades to its Variables and to all API_Tokens scoped to that Environment; API_Tokens scoped at the Project level (environment_id NULL) are unaffected by an Environment delete since they aren't FK-linked to that Environment (Req 2.6).
- Deleting an Environment does not touch API_Tokens scoped to sibling Environments or to the Project as a whole.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system—essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

The prework analysis above classified every acceptance criterion; criteria classified as UI-interaction examples (Requirements 8, 9, 10, 11), infrastructure/deployment/documentation checks (Requirements 12.1, 12.2, 12.4-12.7, 13, 14.3, 15.1, 15.2, 15.6), and performance/footprint benchmarks (Requirement 16) are excluded from property-based testing per the guidance above and are instead covered by component/interaction tests, integration/smoke tests, and benchmark tests respectively (see Testing Strategy). The remaining criteria — almost entirely pure validation, storage-invariant, encryption, and authorization/authentication logic — are strong PBT candidates and are consolidated below, removing redundancy identified during property reflection (e.g., merging the "encrypt" and "decrypt" halves of Requirement 4 into one round-trip property, merging Requirement 5's and Requirement 7's token-scope criteria into one accessibility property, and merging the several "no secret in logs" criteria from Requirements 4, 14, and 15 into one content-safety property).

### Property 1: Project creation validity and uniqueness

*For any* candidate Project name and *for any* set of existing Projects, creating a Project succeeds and returns an identifier if and only if the name's trimmed length is between 1 and 100 characters and no existing Project's trimmed name matches it under case-insensitive comparison; on success the stored name equals the trimmed input, and on failure no Project is created.

**Validates: Requirements 1.1, 1.2, 1.3**

### Property 2: Environment creation validity and uniqueness within a Project

*For any* candidate Environment name and *for any* Project with an existing set of Environments, creating the Environment succeeds if and only if the name is 1-100 characters long, contains only letters, digits, hyphens, and underscores, and no existing Environment in that same Project matches it under case-insensitive comparison.

**Validates: Requirements 2.1, 2.2, 2.3, 2.5**

### Property 3: Environment name scoping is independent per Project

*For any* two distinct Projects and *for any* Environment name, creating an Environment with that name in one Project never conflicts with, and is unaffected by, an Environment of the same name existing in the other Project; listing Environments for a Project returns exactly the Environments scoped to that Project and none from any other Project.

**Validates: Requirements 2.4, 2.8**

### Property 4: Confirmed deletion cascades completely; unconfirmed deletion is rejected

*For any* Project or Environment populated with an arbitrary tree of Environments, Variables, and API_Tokens, a deletion request without an explicit confirmation is rejected and leaves all data unchanged, while a confirmed deletion request removes the target and every descendant Environment and Variable, and revokes every API_Token scoped to the target or to any of its descendant Environments, such that none of them remain retrievable afterward.

**Validates: Requirements 1.4, 1.6, 2.6, 2.7, 8.5**

### Property 5: Project listing is ordered and reports accurate Environment counts

*For any* sequence of created Projects, each with an arbitrary number of Environments, listing Projects returns them ordered by creation time ascending, and each returned entry's Environment count equals the actual number of Environments currently scoped to that Project.

**Validates: Requirements 1.5**

### Property 6: Variable validation is identical for create and update, and Keys are immutable

*For any* candidate Key and Value, creating a Variable succeeds if and only if the Key is non-empty, at most 255 characters, contains only letters, digits, and underscores, is not already used (exact, case-sensitive match) within the target Environment, and the Value is at most 65,536 characters; the identical validation predicate governs update requests for Value/Secret_Flag, and *for any* existing Variable, an update request that supplies a Key different from its current Key is always rejected regardless of the new Key's own validity.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.9**

### Property 7: Variable updates are durable

*For any* existing Variable and *for any* valid new Value and Secret_Flag, after a successful update, a subsequent read of that Variable returns exactly the updated Value and Secret_Flag.

**Validates: Requirements 3.5**

### Property 8: Variable deletion is complete

*For any* existing Variable, after a successful delete request, the Variable no longer appears in the Environment's Variable list and any direct lookup by its Key returns a not-found error.

**Validates: Requirements 3.6**

### Property 9: Variable listing never exposes secret content

*For any* Environment containing an arbitrary mix of secret and non-secret Variables, the list response includes the Key and Secret_Flag of every Variable, includes the Plaintext_Value only for Variables whose Secret_Flag is false, and never includes the Plaintext_Value or Encrypted_Value of any Variable whose Secret_Flag is true.

**Validates: Requirements 3.7**

### Property 10: Secret encryption round-trip and storage invariant

*For any* Plaintext_Value, encrypting it as a Secret_Variable and then decrypting it (whether via the explicit reveal operation, a copy operation, or an External_API read) always yields back the original Plaintext_Value; at every point while Secret_Flag is true, the persisted row holds only an Encrypted_Value distinct from the plaintext and no Plaintext_Value; toggling Secret_Flag from false to true replaces the stored plaintext with its encryption without changing the logical value, and toggling from true to false replaces the stored ciphertext with its decryption without changing the logical value, in both directions round-tripping to the same value that existed before the toggle.

**Validates: Requirements 4.1, 4.2, 4.3, 3.8, 4.8, 4.9**

### Property 11: Decryption with an incorrect Master_Key fails safely

*For any* Plaintext_Value encrypted under one Master_Key, attempting to decrypt the resulting Encrypted_Value with any different Master_Key always results in the generic decryption-failure error, never in a successfully returned value, and never exposes the raw Encrypted_Value or an internal exception message in the response.

**Validates: Requirements 4.7, 15.4**

### Property 12: No sensitive material ever appears in logs or audit entries

*For any* sequence of System operations involving arbitrary Secret_Variable Plaintext_Values, Encrypted_Values, API_Token full values, Admin_Credential passwords, or the Master_Key value, no line written to application log output or any row written to the Audit_Log, at any log level, contains that sensitive value as a substring.

**Validates: Requirements 4.4, 14.1, 14.2, 15.5**

### Property 13: API_Token accessibility is determined exactly by its scope and revocation state

*For any* API_Token created with a Project scope or a specific Project-Environment scope, and *for any* request to the External_API, the request is served with exactly the Variables of the targeted Environment if and only if the token is unrevoked and its scope covers that Project (for a Project-scoped token, every Environment within it; for an Environment-scoped token, only that one Environment); requests targeting any Project or Environment outside the token's scope, or any Project or Environment identifier that does not exist, are rejected identically as forbidden; once a token is revoked, every subsequent request using it is rejected as unauthorized regardless of scope.

**Validates: Requirements 5.1, 5.3, 5.4, 5.8, 7.1, 7.2, 7.8**

### Property 14: External_API token format validation is uniform across all endpoints

*For any* External_API endpoint and *for any* request presenting no API_Token or a value that does not conform to the fixed generated token format, the request is rejected as unauthorized before any Database lookup occurs, and this holds identically regardless of which External_API endpoint is targeted.

**Validates: Requirements 5.2**

### Property 15: Single-variable fetch performs exact, case-sensitive Key matching

*For any* Environment's set of Variable Keys and *for any* requested Key string, the single-Variable fetch endpoint returns the matching Variable's decrypted Value if and only if some Key in the Environment is exactly, case-sensitively equal to the requested string, and returns a not-found error otherwise.

**Validates: Requirements 5.5, 5.6**

### Property 16: Dotenv_Export formatting is correct and decrypted

*For any* Environment containing an arbitrary set of Variables (including none), the Dotenv_Export output consists of exactly one `KEY=VALUE` line per Variable with all Secret_Variable values decrypted, contains no other lines, and is the empty string when the Environment has no Variables.

**Validates: Requirements 5.7, 10.2**

### Property 17: Rejection precedence ordering is deterministic

*For any* request to the External_API or Admin_API that simultaneously satisfies more than one rejection condition among missing/malformed credential, revoked credential, insufficient scope/permission, and nonexistent target resource, the response returned always corresponds to the single highest-precedence applicable condition (credential format, then revocation, then scope/authorization), and never reveals whether a resource referenced by a lower-precedence condition exists.

**Validates: Requirements 5.9, 14.5**

### Property 18: Admin login succeeds for correct credentials and fails uniformly otherwise

*For any* registered Admin_Credential and *for any* submitted username/password pair, login succeeds and establishes an Admin_Session if and only if the submitted username and password exactly match that credential; for every other combination — wrong password for an existing username, a nonexistent username, or malformed input — login is rejected with the identical error message and status, regardless of which condition caused the failure.

**Validates: Requirements 6.1, 6.2**

### Property 19: Admin_Credential passwords are never stored recoverably

*For any* password used to create or update an Admin_Credential, the persisted record never equals, and cannot be trivially transformed back into, the plaintext password.

**Validates: Requirements 6.3**

### Property 20: Admin_API access is determined solely by current session/token validity

*For any* Admin_Session or Admin_Token and *for any* sequence of time advancement, logout, or revocation applied to it, an Admin_API request authenticated with that credential is accepted if and only if the credential has not been revoked or logged out and has not exceeded its expiration; presenting at least one currently valid credential (session or token) is sufficient to authorize the request regardless of the validity of the other.

**Validates: Requirements 6.4, 6.5, 6.6**

### Property 21: Token creation rejects nonexistent scope targets

*For any* request to create an API_Token, the request is rejected with a not-found error if the specified Project identifier, or the specified Project-Environment pair, does not currently exist, and is rejected with a validation error if no Project scope is specified at all.

**Validates: Requirements 7.3, 7.4**

### Property 22: API_Token full value is retrievable only once

*For any* created API_Token, the full token value is present in the creation response and in no other response ever produced by the System afterward — not in any subsequent list, detail, or retrieval call for that token — regardless of how many times or in what order those calls are made.

**Validates: Requirements 7.5, 7.6, 7.7**

### Property 23: Revoking an already-revoked or nonexistent token always errors

*For any* API_Token identifier, a revoke request succeeds at most once for that identifier; a revoke request for an identifier that does not exist, or that has already been revoked, always returns a descriptive error and never changes stored state.

**Validates: Requirements 7.9**

### Property 24: Master_Key format validation gates startup

*For any* string supplied as the Master_Key environment variable, the Backend_API starts successfully if and only if the string decodes as a 32-byte, url-safe base64-encoded value; any other string causes startup to fail before the Backend_API accepts requests.

**Validates: Requirements 15.3**

### Property 25: Audit log completeness for rejected requests

*For any* request to the External_API or Admin_API that is rejected as unauthorized or forbidden, exactly one Audit_Log entry is created recording the requested resource identifier, a timestamp, and a rejection reason categorized as either "unauthorized" or "forbidden" matching the actual cause, and that entry contains no Plaintext_Value, Encrypted_Value, API_Token full value, or Admin_Credential content.

**Validates: Requirements 14.4**

### Property 26: Audit log completeness for successful administrative actions

*For any* successful create, update, delete, or reveal action performed through the Admin_API, exactly one Audit_Log entry is created recording the acting identity, the affected resource identifier, the action type, and a timestamp, and that entry contains no Plaintext_Value, Encrypted_Value, API_Token full value, or Admin_Credential content.

**Validates: Requirements 14.6**

## Database Configuration and Fallback Logic

Configuration is read once at startup from environment variables:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string (e.g. `postgresql+psycopg://user:pass@host/db`). Presence enables the PostgreSQL path. |
| `TURSO_DATABASE_URL` | Remote Turso Cloud database URL (`libsql://...`). |
| `TURSO_AUTH_TOKEN` | Turso Cloud auth token. |
| `TURSO_DB_PATH` | Local embedded Turso file path (default `/data/envvault.db`). |

Startup resolution (evaluated in this fixed order, per Req 12.2, 12.4-12.7):

```mermaid
flowchart TD
    A[Start] --> B{DATABASE_URL set?}
    B -- yes --> C[Attempt PostgreSQL connect]
    C -- success --> D[Use PostgreSQL]
    C -- fail --> E[Log warning: PG unreachable, falling back]
    E --> H
    B -- no --> F{TURSO_DATABASE_URL and TURSO_AUTH_TOKEN both set?}
    F -- yes --> G[Attempt Turso Cloud sync]
    G -- success --> I[Use Turso Cloud synced replica]
    G -- fail --> J[Log warning: sync unreachable, falling back]
    J --> H
    F -- one only set --> K[Log warning: incomplete Turso Cloud config, falling back]
    K --> H
    F -- neither set --> H[Use local embedded Turso file]
```

- A single `get_engine()` factory implements this flowchart once at process startup and returns a SQLAlchemy `Engine`; the rest of the application is unaware of which branch was taken, which is what makes identical schema/behavior across backends (Req 12.3) achievable — every ORM model, query, and constraint is backend-agnostic SQLAlchemy Core/ORM, with the `sqlalchemy-libsql` dialect (`sqlite+libsql://` for local file, with `sync_url`/`auth_token` connect args for cloud sync) [sqlalchemy-libsql](https://pypi.org/project/sqlalchemy-libsql/) and the standard PostgreSQL dialect used interchangeably behind that one factory.
- PostgreSQL is checked and preferred first, and if configured but unreachable, falls back all the way to local embedded Turso (not to Turso Cloud), per Req 12.2's explicit precedence over Turso Cloud.
- All three backends run the identical Alembic migration set at startup, so table/column/constraint definitions never diverge.
- The same automated test suite backing the properties in "Correctness Properties" is run against both a local Turso file and a PostgreSQL instance in CI to give confidence in Req 12.3's cross-backend equivalence claim (see Testing Strategy).

## Frontend Design (Admin_UI)

Svelte + Vite + Tailwind, built to static assets served by the Backend_API. State is organized around a small set of Svelte stores backed by API calls; there is no client-side routing framework beyond Vite's own — a lightweight hash or path router (`svelte-spa-router` or a hand-rolled equivalent) keeps the bundle small.

### Component / Store Structure

```
src/
  stores/
    session.ts        // current Admin_Session state, login/logout
    projects.ts        // Project list + selected Project
    environments.ts     // Environments for selected Project
    variables.ts        // Variables for selected Environment, reveal state map
    tokens.ts           // API_Tokens for selected Project
  routes/
    Login.svelte
    ProjectList.svelte
    ProjectDetail.svelte     // Environment list within a Project
    EnvironmentDetail.svelte // Variable list + copy-as-.env
    TokenList.svelte
  components/
    ConfirmDialog.svelte     // reusable confirm-before-destructive-action prompt
    VariableRow.svelte       // key, masked/unmasked value, reveal + copy controls
    OneTimeTokenDisplay.svelte
    Toast.svelte              // copy-success / error confirmations
```

### Secret Reveal/Mask State Machine

Each Variable row's reveal state lives only in the `variables` store's in-memory map (`revealed: Set<variableId>`), never persisted, so it resets automatically whenever the store is torn down:

- Default state on load: masked (Req 9.1).
- Reveal click → calls `POST /admin/api/variables/{id}/reveal`; on success adds the id to `revealed` and stores the returned Plaintext_Value in the row's local state; on failure shows a Toast error and leaves the id out of `revealed` (Req 9.2, 9.3).
- The `variables` store is entirely re-initialized (a fresh empty `revealed` set) whenever: the Variable list is reloaded, the selected Environment changes, or the selected Project changes — implemented by keying the store's lifecycle to `(projectId, environmentId)` so switching either identifier discards prior reveal state (Req 9.4).
- Add/Edit forms keep their own local component state independent of the list; on API rejection the component displays the field-level error returned by the Admin_API next to the relevant input and does not clear the form (Req 9.6). On success the parent list store is updated from the API's confirmed response, and the row is rendered masked/unmasked strictly according to the confirmed `secret_flag` (Req 9.5, 9.7) — the UI never assumes its own optimistic guess about masking.

### Copy-as-.env and Single-Value Copy

Both copy actions follow the same pattern to satisfy Req 10.1-10.5:

1. Always re-fetch the decrypted value/export from the Admin_API immediately before copying (never copy from currently-displayed/cached state), so the clipboard content reflects the authoritative current value regardless of the row's masked/revealed UI state.
2. On fetch failure: show an error Toast, write nothing to the clipboard, and leave the row/Environment's masked/revealed display state untouched.
3. On fetch success, attempt `navigator.clipboard.writeText(...)`. On a clipboard API failure/denial: show an error Toast and do not fall back to rendering the plaintext on screen automatically — the value the user just fetched is discarded from any visible UI state, satisfying "SHALL NOT display the decrypted content as a fallback without explicit Admin_User action."
4. On success: show a confirmation Toast with a minimum 2s / maximum 5s auto-dismiss timer (`setTimeout` with a floor delay), per Req 10.3.

### One-Time API_Token Display

`OneTimeTokenDisplay.svelte` receives the full token value only as a transient prop immediately after a successful create call — it is never written into the `tokens` store (which only ever holds prefix + metadata, matching what the Admin_API returns per Req 7.6/7.7). This makes "cannot redisplay after dismissal" structural: once the component unmounts or the parent clears the transient prop, no code path in the app retains the value (Req 11.3). If the component itself fails to render (an exception during mount), the parent retains the already-created token record and shows a retry button that re-attempts mounting `OneTimeTokenDisplay` with the same still-in-memory value, rather than discarding it (Req 11.4). A copy-failure while the display is visible keeps the display open and offers a manual-select fallback (Req 11.10).

## Deployment Design

### Dockerfile (multi-stage)

```dockerfile
# --- stage 1: build Admin_UI ---
FROM node:20-slim AS ui-build
WORKDIR /ui
COPY admin_ui/package*.json ./
RUN npm ci
COPY admin_ui/ ./
RUN npm run build   # -> /ui/dist

# --- stage 2: runtime ---
FROM python:3.12-slim AS runtime
WORKDIR /app
COPY backend/pyproject.toml backend/poetry.lock* ./
RUN pip install --no-cache-dir .
COPY backend/ ./
COPY --from=ui-build /ui/dist ./admin_ui/dist
ENV TURSO_DB_PATH=/data/envvault.db
VOLUME ["/data"]
EXPOSE 8000
CMD ["uvicorn", "envvault.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

The build stage keeps `node_modules` and source maps out of the final image; only the compiled `dist/` static assets are copied into the runtime stage, keeping the image small and satisfying the low-footprint goals in Req 16.

### docker-compose.yml

```yaml
services:
  envvault:
    build: .
    ports:
      - "8080:8000"          # documented host port -> container port
    environment:
      MASTER_KEY: "${MASTER_KEY}"          # required for any secret operation
      # Optional overrides (uncomment / set to switch backend):
      # DATABASE_URL: "postgresql+psycopg://user:pass@postgres:5432/envvault"
      # TURSO_DATABASE_URL: "libsql://your-db.turso.io"
      # TURSO_AUTH_TOKEN: "..."
      ADMIN_SESSION_TTL_SECONDS: "86400"
    volumes:
      - envvault_data:/data   # persists the local embedded Turso file across restarts
    restart: unless-stopped

volumes:
  envvault_data:
```

- `docker compose up` alone starts EnvVault against the local embedded Turso file with no other configuration (Req 13.2, 13.5), as long as `MASTER_KEY` is present in the environment (Req 13.5).
- The named volume `envvault_data` mounted at `/data` (matching `TURSO_DB_PATH`) is what makes stop/restart data retention (Req 13.8) hold — the SQLite/libSQL file lives entirely inside the mounted volume, not in the container's writable layer.
- Required env var: `MASTER_KEY`. Optional: `DATABASE_URL`, `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, `TURSO_DB_PATH`, `ADMIN_SESSION_TTL_SECONDS`. These are enumerated in project documentation (README) alongside VPS/local run instructions (Req 13.4).
- Startup readiness: Uvicorn binds and the health endpoint (`GET /healthz`, unauthenticated, returns `{"status":"ok"}` plus whether a Master_Key is configured) responds well within the 30-second/5-second budgets in Req 13.1 and 16.1, since there is no heavy migration or asset compilation at container start (migrations run against a small schema; assets are pre-built).

## Security Considerations

- **HTTPS / reverse proxy**: EnvVault's Uvicorn process serves plain HTTP only; documentation instructs operators to terminate TLS at a reverse proxy (Caddy or nginx) in front of the container and provides a concrete example Caddyfile (`example.com { reverse_proxy envvault:8000 }`) as the documented concrete method required by Req 14.3. The Admin_Session cookie is marked `Secure` whenever the app detects it is behind `X-Forwarded-Proto: https`, so operators who follow the documented proxy setup automatically get secure cookies.
- **Audit logging design**: a single `AuditLogger` service wraps every Admin_API mutation/reveal and every External_API/Admin_API auth rejection. It receives only structured, pre-sanitized fields (`actor`, `action`, `resource_type`, `resource_id`, `outcome`, `reason`) — it has no code path that accepts a raw Variable Value, API_Token value, or password, which is what makes Req 14.1/14.2/4.4 true by construction rather than by a runtime redaction filter that could be bypassed. The same `AuditLogger` call sites are exercised by Properties 25 and 26.
- **No-secrets-in-logs enforcement**: the application logger is configured with a custom `logging.Filter` that raises in test/CI builds (and best-effort redacts in production) if a log record's rendered message matches a small set of known-sensitive value patterns (active Fernet tokens, active API_Token hashes' corresponding plaintext held only transiently in memory during creation, the Master_Key). This filter is a defense-in-depth backstop; the primary guarantee is architectural — Plaintext_Value, Encrypted_Value, full API_Token values, and the Master_Key are only ever passed as function arguments within the Encryption_Service/auth dependencies and are never interpolated into any log-formatting call in the codebase, verified by Property 12's test sweep of captured log output.
- **Admin_Token and API_Token storage**: both are stored only as SHA-256 hashes (Req 7.6, and symmetrically for Admin_Token), so a Database compromise alone cannot yield usable credentials, matching the same defense-in-depth posture as the encrypted Secret_Variable storage.

## Error Handling

- Validation errors (Req 1.2/1.3, 2.2/2.3, 3.2/3.3, 7.3): HTTP 422 with `{"field": "<name>", "message": "<human-readable reason>"}`; FastAPI/Pydantic validators implement the length/character-class checks declaratively so the same predicate is reused for both create and update (Property 6).
- Not-found errors (Req 1.6, 2.7, 3.9, 7.4, 7.9 for unknown tokens): HTTP 404 with `{"message": "..."}`; raised by a shared `get_or_404` helper used by every Admin_API resource lookup, so the shape is consistent across resource types.
- Admin_API auth errors (Req 6.2, 6.4): HTTP 401 with a single fixed message (`"Invalid credentials"` for login, `"Authentication required"` for missing/invalid session/token) — the same literal string regardless of which sub-condition triggered it, implementing Property 18's uniformity requirement directly in the response-construction code (one return statement, not several with different text).
- External_API errors (Req 5.2-5.4, 5.9): HTTP 401 for missing/malformed/revoked token, HTTP 403 for out-of-scope/nonexistent target, constructed by the layered `require_api_token` dependency described earlier so precedence is enforced by control flow rather than a lookup table.
- Decryption failures (Req 4.7, 15.4): HTTP 500 with `{"message": "Unable to decrypt value"}` — the `cryptography.fernet.InvalidToken` exception is caught at the Encryption_Service boundary and never allowed to propagate its own message or the ciphertext into the response or logs.
- Master_Key configuration errors (Req 4.6, 15.2, 15.3): a missing key raises a `MasterKeyNotConfigured` error only when a secret-requiring operation is invoked (HTTP 503, `{"message": "Master key is not configured"}`); a malformed key is validated once at startup (attempting to construct `Fernet(key)` and catching the resulting `ValueError`) and, if invalid, the process exits non-zero before Uvicorn starts accepting connections, satisfying Req 15.3's "fail to start" requirement.
- Clipboard/UI errors (Req 10.4, 10.5, 11.10): handled entirely client-side as described in Frontend Design; the Admin_API is never involved in clipboard failures.

## Testing Strategy

**Property-based tests** (Python: `hypothesis`, run against the FastAPI app via `httpx.AsyncClient`/`TestClient` with a fresh in-memory/temp-file database per test): each of Properties 1-26 above is implemented as exactly one Hypothesis test, configured for a minimum of 100 examples (`@settings(max_examples=100)`), tagged with a comment referencing its design property number, e.g.:

```python
# Feature: envvault, Property 10: Secret encryption round-trip and storage invariant
@given(plaintext=st.text(min_size=0, max_size=65536))
@settings(max_examples=100)
def test_secret_round_trip(plaintext):
    ...
```

The same property test modules are parameterized (via a pytest fixture) to run once against a temp-file Turso/libSQL engine and once against a PostgreSQL test container, giving executable evidence for Req 12.3's cross-backend equivalence claim without writing a second copy of each test.

**Unit / example tests** (`pytest`, no Hypothesis) cover:
- Finite-configuration-space Database selection branches (Req 12.1, 12.2, 12.5, 12.6): one example test per one of the four PG/TursoCloud boolean combinations.
- Startup/missing-Master_Key behavior (Req 4.5, 4.6, 15.1, 15.2): a handful of concrete startup scenarios.
- Not-found edge cases for each resource type (Req 1.6, 2.7, 3.9), each as one concrete example, since the space of "the id doesn't exist" has no meaningful internal variation once the general validity/scope properties above already exercise the "exists and is valid" branch.

**Integration / smoke tests**:
- Container smoke test: build the Docker image, `docker compose up`, and poll `/healthz` until it responds within the Req 13.1/16.1 time budgets.
- PostgreSQL/Turso Cloud unreachable-at-startup fallback (Req 12.4, 12.7): start the Backend_API against a deliberately unreachable PG/Turso Cloud endpoint and assert the fallback warning is logged and the local Turso path is used instead.
- Restart data retention (Req 13.8): start the compose stack, write a Secret_Variable, `docker compose stop && docker compose up`, and confirm the value round-trips correctly through the same volume.

**Frontend component/interaction tests** (Vitest + Svelte Testing Library) cover the UI state-transition behaviors identified as non-PBT in the prework (Requirements 8, 9, 10, 11's UI-specific criteria): list-without-reload, confirm-before-delete, error-next-to-field, re-mask-on-navigation, one-time-token-display lifecycle, and clipboard success/failure Toast behavior — each driven by mocked Admin_API responses rather than a live backend.

**Performance/footprint checks** (Req 16): a CI job measures container cold-start-to-healthy time, a load test issuing a 200-variable list request under the specified CPU/RAM allocation, `vite build`'s reported initial-chunk size, and idle RSS of the running process, each compared against its fixed threshold — these are benchmark assertions, not property-based tests, since the requirement is about absolute resource bounds rather than input-varying logic.
