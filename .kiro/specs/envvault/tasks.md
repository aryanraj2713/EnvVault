# Implementation Plan: EnvVault

## Overview

This plan builds EnvVault incrementally: backend foundation (config, DB abstraction, encryption, audit) → admin auth → resource CRUD (Project → Environment → Variable → API_Token) → External_API → audit wiring → app assembly, in parallel with the Svelte/Vite/Tailwind Admin_UI (stores → components/routes), followed by deployment packaging (Dockerfile/compose) and cross-backend/performance verification. Backend uses Python (FastAPI, SQLAlchemy 2.0, `cryptography` Fernet, `hypothesis`, `pytest`). Frontend uses TypeScript/Svelte, Vite, Tailwind, Vitest + Svelte Testing Library. Each property test task references its Property number from design.md and the Requirements clauses it validates.

## Tasks

- [x] 1. Set up backend project structure and configuration
  - [x] 1.1 Initialize Python backend project structure and dependencies
    - Create `backend/` package layout (`envvault/` package, `pyproject.toml`) with FastAPI, Uvicorn, SQLAlchemy 2.0, `cryptography`, `alembic`, `passlib`/`argon2-cffi`, `pytest`, `hypothesis`, `httpx` declared as dependencies
    - _Requirements: 16 (footprint goals informing minimal dependency set)_
  - [x] 1.2 Implement configuration loader for environment variables
    - Read `DATABASE_URL`, `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, `TURSO_DB_PATH`, `MASTER_KEY`, `ADMIN_SESSION_TTL_SECONDS` once at startup into a typed settings object
    - _Requirements: 12.1, 12.2, 12.5, 12.6, 13.4, 15.1_
  - [x] 1.3 Implement Master_Key startup validation
    - Validate `MASTER_KEY` decodes as a 32-byte, url-safe base64 value by constructing `Fernet(key)`; exit non-zero before Uvicorn accepts connections if invalid; permit startup with a logged configuration warning if the variable is absent entirely
    - _Requirements: 4.5, 15.2, 15.3_
  - [ ]* 1.4 Write property test for Master_Key format validation gating startup
    - **Property 24: Master_Key format validation gates startup**
    - **Validates: Requirements 15.3**
  - [x] 1.5 Implement health check endpoint
    - Add unauthenticated `GET /healthz` returning `{"status": "ok"}` plus whether a Master_Key is configured
    - _Requirements: 13.1, 16.1_

- [x] 2. Implement database models and abstraction layer
  - [x] 2.1 Define SQLAlchemy ORM models and constraints
    - Implement `Project`, `Environment`, `Variable`, `API_Token`, `Admin_Credential`, `Admin_Session`, `Admin_Token`, `Audit_Log` models with surrogate UUID `id`, `created_at`/`updated_at`, `name_normalized` uniqueness columns, the Variable plaintext/encrypted `CHECK` constraint, and `ON DELETE CASCADE` foreign keys
    - _Requirements: 1.1, 1.2, 2.3, 2.4, 3.2, 4.2, 7.2, 7.3, 6.3, 12.3_
  - [x] 2.2 Implement Alembic migrations for the schema
    - Generate the initial migration set so table/column/constraint definitions are identical across backends
    - _Requirements: 12.3_
  - [x] 2.3 Implement engine factory with PostgreSQL/Turso Cloud/local fallback resolution
    - Implement `get_engine()` following the fixed precedence: PostgreSQL if `DATABASE_URL` set and reachable → Turso Cloud sync if both `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` set and reachable → local embedded Turso file otherwise; log descriptive warnings on each fallback path
    - _Requirements: 12.1, 12.2, 12.4, 12.5, 12.6, 12.7_
  - [ ]* 2.4 Write unit tests for database selection branches
    - One concrete example test per each of the four PostgreSQL/Turso-Cloud boolean configuration combinations
    - _Requirements: 12.1, 12.2, 12.5, 12.6_
  - [ ]* 2.5 Write integration test for PostgreSQL/Turso Cloud unreachable-at-startup fallback
    - Start the Backend_API against a deliberately unreachable PostgreSQL/Turso Cloud endpoint and assert the fallback warning is logged and the local Turso path is used
    - _Requirements: 12.4, 12.7_

- [x] 3. Checkpoint - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Implement Encryption Service and Audit Logger
  - [x] 4.1 Implement Encryption_Service (Fernet wrapper)
    - Implement `encrypt`/`decrypt` using `Fernet(MASTER_KEY)`, raising a `MasterKeyNotConfigured` error when invoked without a configured key and catching `InvalidToken` to raise a generic decryption-failure error
    - _Requirements: 4.1, 4.3, 4.6, 4.7, 15.4, 15.5_
  - [ ]* 4.2 Write property test for decryption failure with an incorrect Master_Key
    - **Property 11: Decryption with an incorrect Master_Key fails safely**
    - **Validates: Requirements 4.7, 15.4**
  - [x] 4.3 Implement AuditLogger service and no-secrets-in-logs filter
    - Implement `AuditLogger` accepting only structured fields (`actor`, `action`, `resource_type`, `resource_id`, `outcome`, `reason`) with no code path accepting raw secret values; add a `logging.Filter` that raises in test/CI builds if a rendered log message contains a known-sensitive value pattern
    - _Requirements: 4.4, 14.1, 14.2, 15.5_
  - [ ]* 4.4 Write property test for no sensitive material in logs or audit entries
    - **Property 12: No sensitive material ever appears in logs or audit entries**
    - **Validates: Requirements 4.4, 14.1, 14.2, 15.5**
  - [ ]* 4.5 Write unit tests for missing-Master_Key startup behavior
    - Concrete scenarios: startup without Master_Key succeeds with a warning, and a secret-requiring operation is rejected with a configuration error while Master_Key remains absent
    - _Requirements: 4.5, 4.6, 15.1, 15.2_

- [x] 5. Checkpoint - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Implement Admin authentication
  - [x] 6.1 Implement Admin_Credential creation and password hashing
    - Store only a salted argon2/bcrypt hash; provide no code path that persists or returns a plaintext password
    - _Requirements: 6.3_
  - [x] 6.2 Implement login/logout endpoints and Admin_Session issuance
    - `POST /admin/api/auth/login` validates username/password against `Admin_Credential`, issues an opaque session id (hashed at rest) on success, and returns the single fixed `"Invalid credentials"` error on any failure without indicating which field or whether the username exists; `POST /admin/api/auth/logout` invalidates the session
    - _Requirements: 6.1, 6.2, 6.5_
  - [ ]* 6.3 Write property test for admin login uniform failure behavior
    - **Property 18: Admin login succeeds for correct credentials and fails uniformly otherwise**
    - **Validates: Requirements 6.1, 6.2**
  - [ ]* 6.4 Write property test for Admin_Credential passwords never being stored recoverably
    - **Property 19: Admin_Credential passwords are never stored recoverably**
    - **Validates: Requirements 6.3**
  - [x] 6.5 Implement `require_admin` auth dependency
    - Accept either a valid `envvault_session` cookie or `Authorization: Bearer <Admin_Token>` header; a session/token is valid only if not revoked/logged-out and not expired (default 24h via `ADMIN_SESSION_TTL_SECONDS`); either credential being valid is sufficient
    - _Requirements: 6.4, 6.6_
  - [ ]* 6.6 Write property test for Admin_API access determined by session/token validity
    - **Property 20: Admin_API access is determined solely by current session/token validity**
    - **Validates: Requirements 6.4, 6.5, 6.6**

- [x] 7. Checkpoint - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Implement Project management endpoints
  - [x] 8.1 Implement create/list/delete Project endpoints
    - `POST /admin/api/projects` (trim/length/uniqueness validation), `GET /admin/api/projects` (created_at asc with Environment counts), `DELETE /admin/api/projects/{id}` (requires `{"confirm": true}`, cascades to Environments/Variables/API_Tokens), guarded by `require_admin`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 8.5_
  - [ ]* 8.2 Write property test for Project creation validity and uniqueness
    - **Property 1: Project creation validity and uniqueness**
    - **Validates: Requirements 1.1, 1.2, 1.3**
  - [ ]* 8.3 Write property test for Project listing order and Environment counts
    - **Property 5: Project listing is ordered and reports accurate Environment counts**
    - **Validates: Requirements 1.5**
  - [ ]* 8.4 Write unit tests for Project not-found error cases
    - Concrete example: operation on a nonexistent Project id returns a not-found error
    - _Requirements: 1.6_

- [x] 9. Implement Environment management endpoints
  - [x] 9.1 Implement create/list/delete Environment endpoints
    - `POST /admin/api/projects/{id}/environments` (format/length/per-Project uniqueness validation), `GET /admin/api/projects/{id}/environments`, `DELETE /admin/api/environments/{id}` (requires `confirm`, cascades to Variables, invalidates scoped API_Tokens)
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 8.5_
  - [ ]* 9.2 Write property test for Environment creation validity and uniqueness within a Project
    - **Property 2: Environment creation validity and uniqueness within a Project**
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.5**
  - [ ]* 9.3 Write property test for Environment name scoping independence per Project
    - **Property 3: Environment name scoping is independent per Project**
    - **Validates: Requirements 2.4, 2.8**
  - [ ]* 9.4 Write unit tests for Environment not-found error cases
    - Concrete example: operation on a nonexistent Environment id within a given Project returns a not-found error
    - _Requirements: 2.7_

- [x] 10. Checkpoint - Ensure all tests pass, ask the user if questions arise.

- [x] 11. Implement Variable management endpoints with secret encryption wiring
  - [x] 11.1 Implement create/update/delete/list/reveal Variable endpoints
    - `POST`/`PUT`/`DELETE /admin/api/variables/{id}` and `POST /admin/api/environments/{id}/variables`, `GET .../variables` (list masks/omits secrets), `POST /admin/api/variables/{id}/reveal`; identical Key/Value validation on create and update, Key immutability on update, and Encryption_Service-backed encrypt/decrypt when Secret_Flag is toggled true→false or false→true
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 4.1, 4.2, 4.3, 4.8, 4.9_
  - [ ]* 11.2 Write property test for Variable validation identity and Key immutability
    - **Property 6: Variable validation is identical for create and update, and Keys are immutable**
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.9**
  - [ ]* 11.3 Write property test for Variable update durability
    - **Property 7: Variable updates are durable**
    - **Validates: Requirements 3.5**
  - [ ]* 11.4 Write property test for Variable deletion completeness
    - **Property 8: Variable deletion is complete**
    - **Validates: Requirements 3.6**
  - [ ]* 11.5 Write property test for Variable listing secret exposure safety
    - **Property 9: Variable listing never exposes secret content**
    - **Validates: Requirements 3.7**
  - [ ]* 11.6 Write property test for secret encryption round-trip and storage invariant
    - **Property 10: Secret encryption round-trip and storage invariant**
    - **Validates: Requirements 4.1, 4.2, 4.3, 3.8, 4.8, 4.9**
  - [ ]* 11.7 Write unit tests for Variable not-found error cases
    - Concrete example: operation on a nonexistent Variable Key within an Environment returns a not-found error
    - _Requirements: 3.9_

- [x] 12. Checkpoint - Ensure all tests pass, ask the user if questions arise.

- [x] 13. Implement API_Token management endpoints
  - [x] 13.1 Implement create/list/revoke API_Token endpoints
    - `POST /admin/api/projects/{id}/tokens` (Project-scope required, Environment-scope optional, generates `evt_`-prefixed token, returns full value once, persists only its SHA-256 hash and prefix), `GET .../tokens` (no full value), `POST /admin/api/tokens/{id}/revoke`
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 7.9_
  - [ ]* 13.2 Write property test for token creation rejecting nonexistent scope targets
    - **Property 21: Token creation rejects nonexistent scope targets**
    - **Validates: Requirements 7.3, 7.4**
  - [ ]* 13.3 Write property test for one-time API_Token retrievability
    - **Property 22: API_Token full value is retrievable only once**
    - **Validates: Requirements 7.5, 7.6, 7.7**
  - [ ]* 13.4 Write property test for revoking an already-revoked or nonexistent token
    - **Property 23: Revoking an already-revoked or nonexistent token always errors**
    - **Validates: Requirements 7.9**
  - [ ]* 13.5 Write property test for confirmed deletion cascades and unconfirmed deletion rejection
    - **Property 4: Confirmed deletion cascades completely; unconfirmed deletion is rejected**
    - **Validates: Requirements 1.4, 1.6, 2.6, 2.7, 8.5**

- [x] 14. Implement External_API auth middleware and endpoints
  - [x] 14.1 Implement `require_api_token` auth dependency with format/revocation/scope precedence
    - Format-validate the presented token before any DB lookup (401 if missing/malformed); hash and look up; revoked → 401; not found or out-of-scope → 403 identically; enforce this precedence order by control flow
    - _Requirements: 5.2, 5.3, 5.4, 5.9_
  - [ ]* 14.2 Write property test for uniform token format validation across all External_API endpoints
    - **Property 14: External_API token format validation is uniform across all endpoints**
    - **Validates: Requirements 5.2**
  - [ ]* 14.3 Write property test for deterministic rejection precedence ordering
    - **Property 17: Rejection precedence ordering is deterministic**
    - **Validates: Requirements 5.9, 14.5**
  - [x] 14.4 Implement list/single-fetch/export External_API endpoints
    - `GET /api/v1/projects/{project}/environments/{environment}/variables` (empty collection if none), `GET .../variables/{key}` (exact case-sensitive match), `GET .../export` (Dotenv_Export, `text/plain`), all decrypting Secret_Variable values via Encryption_Service
    - _Requirements: 5.1, 5.5, 5.6, 5.7, 5.8_
  - [ ]* 14.5 Write property test for API_Token accessibility determined by scope and revocation
    - **Property 13: API_Token accessibility is determined exactly by its scope and revocation state**
    - **Validates: Requirements 5.1, 5.3, 5.4, 5.8, 7.1, 7.2, 7.8**
  - [ ]* 14.6 Write property test for exact case-sensitive single Variable fetch
    - **Property 15: Single-variable fetch performs exact, case-sensitive Key matching**
    - **Validates: Requirements 5.5, 5.6**
  - [ ]* 14.7 Write property test for Dotenv_Export formatting correctness
    - **Property 16: Dotenv_Export formatting is correct and decrypted**
    - **Validates: Requirements 5.7, 10.2**

- [x] 15. Checkpoint - Ensure all tests pass, ask the user if questions arise.

- [x] 16. Wire audit logging into auth and admin mutation flows
  - [x] 16.1 Wire AuditLogger into auth rejection paths and admin mutation/reveal success paths
    - Call `AuditLogger` from `require_api_token`/`require_admin` on every unauthorized/forbidden rejection, and from every Admin_API create/update/delete/reveal endpoint on success, passing only structured fields
    - _Requirements: 14.4, 14.6_
  - [ ]* 16.2 Write property test for audit log completeness on rejected requests
    - **Property 25: Audit log completeness for rejected requests**
    - **Validates: Requirements 14.4**
  - [ ]* 16.3 Write property test for audit log completeness on successful administrative actions
    - **Property 26: Audit log completeness for successful administrative actions**
    - **Validates: Requirements 14.6**

- [ ] 17. Wire backend application and static Admin_UI mount
  - [x] 17.1 Wire FastAPI app: routers, static mount, startup checks
    - Assemble `app = FastAPI()` with `external_api_router` under `/api/v1`, `admin_api_router` under `/admin/api`, `StaticFiles` mount for `admin_ui/dist` at `/`, and run Master_Key/engine startup checks before accepting requests
    - _Requirements: 13.1, 13.5, 15.3_
  - [ ]* 17.2 Write integration test exercising the full backend flow end-to-end
    - Login → create Project → create Environment → create/update/reveal Variable → create/revoke API_Token → External_API fetch/export, via `httpx.AsyncClient` against the assembled app
    - _Requirements: 1, 2, 3, 4, 5, 6, 7_

- [x] 18. Checkpoint - Ensure all backend tests pass, ask the user if questions arise.

- [x] 19. Set up frontend project structure
  - [x] 19.1 Scaffold Vite + Svelte + TypeScript + Tailwind project and API client wrapper
    - Initialize `admin_ui/` with Vite's Svelte-TS template, configure Tailwind with purge/JIT for bundle size, implement a small `apiClient` wrapper (fetch with credentials, JSON handling, error shape parsing)
    - _Requirements: 16.3_
  - [x] 19.2 Implement app shell and lightweight router
    - Implement a hand-rolled or `svelte-spa-router`-based router wiring `Login`, `ProjectList`, `ProjectDetail`, `EnvironmentDetail`, `TokenList` routes and an authenticated-route guard using the session store
    - _Requirements: 8, 9, 11_

- [x] 20. Implement frontend stores
  - [x] 20.1 Implement session store
    - Login/logout actions, current Admin_User authentication state, redirect-to-login on 401
    - _Requirements: 6.1, 6.2, 6.5_
  - [x] 20.2 Implement projects store
    - Load/create/delete Project actions backed by Admin_API calls
    - _Requirements: 8.1, 8.2, 8.4, 8.7_
  - [x] 20.3 Implement environments store
    - Load/create/delete Environment actions scoped to the selected Project
    - _Requirements: 8.6, 8.8, 8.9_
  - [x] 20.4 Implement variables store with reveal-state lifecycle
    - In-memory `revealed: Set<variableId>` keyed to `(projectId, environmentId)`, reset whenever list reloads or the selected Environment/Project changes
    - _Requirements: 9.1, 9.2, 9.4, 9.5, 9.7_
  - [x] 20.5 Implement tokens store
    - Load/create/revoke API_Token actions, storing only prefix + metadata (never the full value) for the selected Project
    - _Requirements: 11.5, 11.7_

- [x] 21. Implement frontend routes and components
  - [x] 21.1 Implement reusable ConfirmDialog component
    - Confirm-before-destructive-action prompt used by Project/Environment/Variable deletion and API_Token revocation
    - _Requirements: 8.3, 9.8, 11.6_
  - [x] 21.2 Implement Login route
    - Login form wired to the session store; displays the single fixed authentication error message on failure
    - _Requirements: 6.1, 6.2_
  - [x] 21.3 Implement ProjectList route
    - Create-Project form with field-level error display, live list update on success, delete with ConfirmDialog and list rollback on API rejection
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.7_
  - [x] 21.4 Implement ProjectDetail route
    - Environment list for the selected Project (with empty-state message), create-Environment form, load-failure error display
    - _Requirements: 8.6, 8.8, 8.9_
  - [x] 21.5 Implement EnvironmentDetail route and VariableRow component
    - Variable list showing Key + masked/unmasked Value per Secret_Flag, reveal control calling the reveal endpoint, add/edit forms with field-level error display and value retention on rejection, delete with ConfirmDialog, re-mask on navigation/reload/Environment or Project switch
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7, 9.8, 9.9, 9.10_
  - [x] 21.6 Implement copy-as-.env and single-value copy controls with Toast
    - Always re-fetch decrypted value/export immediately before copying; on fetch failure show an error and preserve prior display state; on clipboard failure show an error without falling back to on-screen plaintext; on success show a Toast visible 2-5 seconds
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5_
  - [x] 21.7 Implement TokenList route and OneTimeTokenDisplay component
    - Create-API_Token form with field-level errors on rejection; one-time, copyable token display that disables further copying once dismissed/confirmed, with a retry control if rendering fails; token list showing scope/creation date/revocation status without full value; revoke with ConfirmDialog and rollback on API rejection
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8, 11.9, 11.10_
  - [ ]* 21.8 Write frontend component/interaction tests
    - Vitest + Svelte Testing Library, mocked Admin_API responses, covering list-without-reload, confirm-before-delete, error-next-to-field, re-mask-on-navigation, one-time-token-display lifecycle, and clipboard success/failure Toast behavior
    - _Requirements: 8, 9, 10, 11_

- [x] 22. Checkpoint - Ensure all frontend tests pass, ask the user if questions arise.

- [x] 23. Implement deployment packaging
  - [x] 23.1 Write multi-stage Dockerfile
    - Stage 1 builds `admin_ui/dist` with `node:20-slim`; stage 2 (`python:3.12-slim`) installs backend dependencies, copies backend source and built UI assets, sets `TURSO_DB_PATH`, declares `/data` volume, exposes port 8000, runs Uvicorn
    - _Requirements: 13.1_
  - [x] 23.2 Write docker-compose.yml
    - `envvault` service building from the Dockerfile, host port mapping, `MASTER_KEY`/optional DB env vars, named volume mounted at `/data`, `restart: unless-stopped`
    - _Requirements: 13.2, 13.3, 13.5, 13.6, 13.7_
  - [x] 23.3 Write README deployment documentation
    - Enumerate required (`MASTER_KEY`) and optional (`DATABASE_URL`, `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, `TURSO_DB_PATH`, `ADMIN_SESSION_TTL_SECONDS`) environment variables, VPS/local run steps, an HTTPS reverse-proxy example (Caddy/nginx), and a Master_Key rotation procedure (decrypt-with-old, re-encrypt-with-new, verify, then discard old)
    - _Requirements: 13.4, 14.3, 15.6_
  - [ ]* 23.4 Write container smoke test
    - Build the Docker image, `docker compose up`, poll `/healthz` until it responds within the Req 13.1/16.1 time budget
    - _Requirements: 13.1, 16.1_
  - [ ]* 23.5 Write restart data-retention integration test
    - Start the compose stack, write a Secret_Variable, stop and restart, confirm the value round-trips correctly through the mounted volume
    - _Requirements: 13.8_

- [x] 24. Implement cross-backend equivalence and performance verification
  - [x] 24.1 Parameterize the test suite to run against both a Turso file engine and a PostgreSQL test container
    - Add a pytest fixture selecting the engine backend so the same property/unit test modules run twice without duplication
    - _Requirements: 12.3_
  - [ ]* 24.2 Run the cross-backend equivalence property/unit suite against both backends
    - Execute the full parameterized suite and confirm identical schema/response-content behavior on both backends
    - _Requirements: 12.3_
  - [ ]* 24.3 Write performance/footprint benchmark tests
    - Measure container cold-start-to-healthy time, a 200-Variable list request latency, `vite build`'s reported initial-chunk size, and idle RSS of the running process against their fixed thresholds
    - _Requirements: 16.1, 16.2, 16.3, 16.4_

- [x] 25. Final checkpoint - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP; they are exclusively test-writing tasks (property, unit, integration, component, smoke, benchmark) and are not implemented by the coding agent per workflow rules.
- Property test tasks each reference exactly one Property number from design.md's "Correctness Properties" section and the Requirements clauses it validates, for traceability.
- Requirements 8-11 UI-interaction criteria, Requirement 12.1/12.2/12.4-12.7/13/14.3/15.1/15.2/15.6 infrastructure criteria, and Requirement 16 performance criteria are intentionally covered by component/interaction, integration/smoke, and benchmark tests rather than property-based tests, per design.md's Testing Strategy.
- Checkpoints ensure incremental validation before moving to the next layer of the system.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "19.1"] },
    { "id": 1, "tasks": ["1.2", "2.1", "19.2"] },
    { "id": 2, "tasks": ["1.3", "1.5", "2.2", "4.1", "20.1", "20.2", "20.3", "20.4", "20.5"] },
    { "id": 3, "tasks": ["1.4", "2.3", "4.3", "21.1"] },
    { "id": 4, "tasks": ["2.4", "2.5", "4.2", "4.4", "4.5", "6.1", "21.2"] },
    { "id": 5, "tasks": ["6.2", "21.3"] },
    { "id": 6, "tasks": ["6.3", "6.4", "6.5", "21.4"] },
    { "id": 7, "tasks": ["6.6", "8.1", "21.5"] },
    { "id": 8, "tasks": ["8.2", "8.3", "8.4", "9.1", "21.6"] },
    { "id": 9, "tasks": ["9.2", "9.3", "9.4", "11.1", "21.7"] },
    { "id": 10, "tasks": ["11.2", "11.3", "11.4", "11.5", "11.6", "11.7", "13.1", "21.8"] },
    { "id": 11, "tasks": ["13.2", "13.3", "13.4", "13.5", "14.1"] },
    { "id": 12, "tasks": ["14.2", "14.3", "14.4"] },
    { "id": 13, "tasks": ["14.5", "14.6", "14.7", "16.1"] },
    { "id": 14, "tasks": ["16.2", "16.3", "17.1"] },
    { "id": 15, "tasks": ["17.2", "23.1"] },
    { "id": 16, "tasks": ["23.2", "24.1"] },
    { "id": 17, "tasks": ["23.3", "23.4", "23.5", "24.2", "24.3"] }
  ]
}
```
