# EnvVault

[![CI](https://github.com/aryanraj2713/EnvVault/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/aryanraj2713/EnvVault/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](./LICENSE)

EnvVault is a self-hosted environment/secret manager. It gives you a small
Admin_UI and Admin_API for organizing Projects and Environments, storing
plain and secret Key/Value variables (secrets are encrypted at rest), and
an External_API that your applications and CI pipelines can call with an
API_Token to fetch a Environment's variables at deploy/runtime.

This document covers deploying EnvVault: required configuration, running
it via Docker Compose or on a VPS, putting it behind HTTPS, switching
databases, and rotating the Master_Key. For a more detailed, single-page
self-hosting walkthrough, see [SELF-HOST.md](./SELF-HOST.md). For how the
system is put together, see [ARCHITECTURE.md](./ARCHITECTURE.md). If
you're contributing code (human or AI agent), see [AGENT.md](./AGENT.md).

## CI status

Every push and pull request to `main` runs three jobs (see
[`.github/workflows/ci.yml`](./.github/workflows/ci.yml)):

| Job | What it does |
| --- | --- |
| Backend tests (pytest) | Installs backend deps with `uv` and runs the full `pytest` suite in `backend/`. |
| Frontend build & test (npm) | `npm ci`, runs Vitest, type-checks with `svelte-check`/`tsc`, and builds the Admin_UI in `admin_ui/`. |
| Docker build | Builds the root multi-stage `Dockerfile` to confirm the image still builds cleanly. |

The badge above reflects the latest run on `main`.

## Environment variables

| Variable | Required? | Description | Default |
| --- | --- | --- | --- |
| `MASTER_KEY` | Required for secret operations | Base64-encoded 32-byte Fernet key used to encrypt/decrypt Secret_Variable values. The Backend_API will start without it, but any request that needs to encrypt or decrypt a secret is rejected until it's set. If it's set but malformed (wrong length/encoding), the Backend_API fails to start. | none |
| `DATABASE_URL` | Optional | PostgreSQL connection string. When set (and reachable), EnvVault uses PostgreSQL instead of the local embedded database. | none |
| `TURSO_DATABASE_URL` | Optional | Turso Cloud database URL. Must be set together with `TURSO_AUTH_TOKEN`. | none |
| `TURSO_AUTH_TOKEN` | Optional | Turso Cloud auth token. Must be set together with `TURSO_DATABASE_URL`. | none |
| `TURSO_DB_PATH` | Optional | Filesystem path to the local embedded Turso database file, used when no PostgreSQL or Turso Cloud configuration is provided (or if it's unreachable). | `/data/envvault.db` |
| `ADMIN_SESSION_TTL_SECONDS` | Optional | Lifetime, in seconds, of an Admin_Session/Admin_Token before it expires. | `86400` (24 hours) |

If `DATABASE_URL` or the Turso Cloud sync target can't be reached at
startup, EnvVault falls back to the local embedded database and logs a
warning rather than failing to start.

## Quick start (Docker Compose)

From the repo root:

```bash
MASTER_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())") \
  docker compose up
```

This builds the image, starts the container, and serves EnvVault on host
port `8080` (mapped to container port `8000`), using the local embedded
database persisted in the `envvault_data` volume. No other environment
variable is required.

Check that it's up:

```bash
curl http://localhost:8080/healthz
```

You should get back `{"status":"ok",...}`. Add `-d` to the `docker compose
up` command to run in the background.

## Running on a VPS

1. Install Docker and the Docker Compose plugin on the VPS.
2. Copy or clone this repository onto the VPS.
3. Set `MASTER_KEY` — either export it in your shell, or put it in a
   `.env` file next to `docker-compose.yml`:

   ```
   MASTER_KEY=your-generated-fernet-key
   ```

4. Start the stack in the background:

   ```bash
   docker compose up -d
   ```

5. Point DNS at the VPS and put a reverse proxy in front of it (see
   below) so the service is reachable over HTTPS rather than exposing
   port `8080` directly to the internet.

Data persists across `docker compose down`/`up` cycles in the
`envvault_data` named volume, as long as you don't remove the volume.

## HTTPS / reverse proxy

Uvicorn (the process running inside the container) serves plain HTTP
only — there's no TLS termination built into EnvVault. **Run it behind a
reverse proxy that terminates HTTPS** before it reaches EnvVault.

The Admin_Session cookie is automatically marked `Secure` once the app
sees an `X-Forwarded-Proto: https` header, which a correctly configured
reverse proxy sets for you.

### Caddy example

```caddyfile
example.com {
    reverse_proxy envvault:8000
}
```

(If Caddy is running outside the Docker network, point it at
`localhost:8080` instead — the host-mapped port from `docker-compose.yml`.)

### nginx example

```nginx
server {
    listen 443 ssl;
    server_name example.com;

    ssl_certificate     /etc/letsencrypt/live/example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/example.com/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
    }
}
```

## Switching databases

By default EnvVault uses a local embedded Turso database file (path
controlled by `TURSO_DB_PATH`, mounted at `/data/envvault.db` in the
container). To use something else, set the corresponding environment
variables in `docker-compose.yml` (or your `.env` file):

- **PostgreSQL**: set `DATABASE_URL` to a PostgreSQL connection string,
  e.g. `postgresql+psycopg://user:pass@host:5432/envvault`.
- **Turso Cloud**: set both `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN`.

If the configured PostgreSQL instance or Turso Cloud sync target can't be
reached at startup, EnvVault falls back to the local embedded database
file and logs a warning identifying the failure — it won't refuse to
start.

## Master_Key rotation procedure

EnvVault does not ship a built-in `rotate-key` command. Rotating the
Master_Key is an operational procedure you run yourself, using the same
`EncryptionService` class (`envvault/encryption.py`) the Backend_API uses
internally. At a high level:

1. **Generate a new key.** Produce a new Fernet key (the same way you
   generated the original `MASTER_KEY`), and keep the old key available —
   don't discard it yet.
2. **Decrypt with the old key.** With the Backend_API still running on the
   *old* `MASTER_KEY`, read every secret Variable row (`secret_flag = 1`)
   and decrypt its `value_encrypted` column using an `EncryptionService`
   instantiated with the old key.
3. **Re-encrypt with the new key.** Using a second `EncryptionService`
   instantiated with the new key, re-encrypt each decrypted plaintext and
   write the result back to `value_encrypted` for that row.
4. **Verify before discarding anything.** Decrypt every updated
   `value_encrypted` value again, this time with the new-key
   `EncryptionService`, and confirm it matches the original plaintext from
   step 2. Do this for every row — a partial rotation with some rows still
   encrypted under the old key will fail to decrypt once the old key is
   gone.
5. **Switch the deployment over.** Only after verification succeeds in
   step 4, update `MASTER_KEY` in your environment/`.env` file to the new
   key and restart the container (`docker compose up -d` picks up the new
   value).
6. **Discard the old key.** Once the Backend_API is confirmed running
   against the new key and serving requests normally, securely delete the
   old key. Until this point, retain it — if step 4's verification ever
   fails, you still need the old key to retry.

Steps 2–4 aren't exposed as an API endpoint or CLI today; you'd implement
them as a small one-off script (or an internal admin task) that imports
`EncryptionService` and iterates over the `Variable` table directly. Treat
this as a maintenance window: run it against a backup first, and don't
restart the container with the new `MASTER_KEY` until you've confirmed
every row round-trips correctly under the new key.

## License

Licensed under the [Apache License 2.0](./LICENSE). Copyright © 2026 Aryan Raj.

<!-- ci-test: this PR exists to exercise the CI/CD pipeline (backend tests, frontend build/test, docker build, docker-image publish). Safe to close/merge without functional impact. -->
