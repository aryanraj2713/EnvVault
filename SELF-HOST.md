# Self-Hosting EnvVault

A single-page walkthrough for running EnvVault on your own infrastructure —
a local machine, a VPS, or any Docker host. For a quick reference on
environment variables and commands, see the [README](./README.md); this
document goes step by step.

## 1. Prerequisites

- Docker Engine 24+ and the Docker Compose plugin (`docker compose version`
  should work).
- A domain name if you want HTTPS via a reverse proxy (recommended for any
  non-local deployment).
- Python 3 available locally just to generate a Master_Key (any machine
  with Python works — it doesn't need to be the host you deploy to).

## 2. Get the code onto your host

```bash
git clone https://github.com/aryanraj2713/EnvVault.git
cd EnvVault
```

Or copy the repository over via `scp`/`rsync` if you don't want to install
git on the host.

## 3. Generate a Master_Key

EnvVault encrypts every secret Variable at rest with a Fernet key supplied
via the `MASTER_KEY` environment variable. Generate one:

```bash
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

This prints a 44-character, url-safe base64 string. Copy it somewhere
safe (a password manager, not source control) — you'll need it every time
you start the container, and losing it means losing access to every
secret Variable already stored.

## 4. Configure environment variables

Create a `.env` file next to `docker-compose.yml`:

```bash
cat > .env <<'EOF'
MASTER_KEY=paste-your-generated-key-here
EOF
```

That's the only variable required to get a working deployment on the
default local embedded database. The full list of variables EnvVault
understands:

| Variable | Required? | Purpose |
| --- | --- | --- |
| `MASTER_KEY` | Yes, for any secret operation | Encrypts/decrypts Secret_Variable values. Absent = starts but rejects secret operations. Malformed = refuses to start. |
| `DATABASE_URL` | No | Switch to PostgreSQL. |
| `TURSO_DATABASE_URL` + `TURSO_AUTH_TOKEN` | No (both together) | Switch to Turso Cloud. |
| `TURSO_DB_PATH` | No | Local embedded DB file path (default `/data/envvault.db`). |
| `ADMIN_SESSION_TTL_SECONDS` | No | Admin session lifetime in seconds (default `86400`, 24h). |

Never commit `.env` to git — the root `.gitignore` already excludes it.

## 5. Start EnvVault

```bash
docker compose up -d
```

This builds the image on first run (multi-stage: Vite build for the
Admin_UI, then the Python/FastAPI backend), starts the container, and
persists data in the `envvault_data` named Docker volume.

Confirm it's healthy:

```bash
curl http://localhost:8080/healthz
# {"status":"ok","master_key_configured":true}
```

At this point the Admin_UI is reachable at `http://<host>:8080`, but
you're talking to it over plain HTTP — fine for local testing, not fine
for anything reachable over the internet. Continue to step 6 for a real
deployment.

## 6. Put it behind HTTPS

Uvicorn (inside the container) only ever serves plain HTTP. For anything
beyond local testing, run a reverse proxy in front of it that terminates
TLS. Two options:

### Option A: Caddy (simplest — automatic HTTPS via Let's Encrypt)

Install Caddy on the host, then create a `Caddyfile`:

```caddyfile
your-domain.example.com {
    reverse_proxy localhost:8080
}
```

Start Caddy (`caddy run` or as a system service). It obtains and renews a
certificate automatically — no manual cert management. EnvVault
automatically marks its session cookie `Secure` once it sees the
`X-Forwarded-Proto: https` header Caddy sends.

### Option B: nginx + certbot

```nginx
server {
    listen 443 ssl;
    server_name your-domain.example.com;

    ssl_certificate     /etc/letsencrypt/live/your-domain.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/your-domain.example.com/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
    }
}

server {
    listen 80;
    server_name your-domain.example.com;
    return 301 https://$host$request_uri;
}
```

Obtain the certificate with `certbot --nginx -d your-domain.example.com`,
then reload nginx.

Either way, point your domain's DNS `A`/`AAAA` record at the host before
requesting a certificate.

## 7. First login

EnvVault ships with no default Admin_Credential — you provision one
directly, since there's no public signup flow. The exact mechanism
depends on how your deployment provisions the first admin account; if
your build doesn't yet expose a first-run setup screen, create the
`AdminCredential` row directly (e.g. a one-off script using
`envvault.admin_credentials.create_admin_credential`, run against the
same database the container uses) before your first login attempt.

## 8. Day-2 operations

### Backups

The entire state lives in the `envvault_data` Docker volume (when using
the default local database) or in your external PostgreSQL/Turso Cloud
instance. Back up whichever one you're using:

```bash
# Volume-based backup (local embedded DB)
docker run --rm -v envvault_data:/data -v "$(pwd)":/backup alpine \
  tar czf /backup/envvault-backup-$(date +%Y%m%d).tar.gz -C /data .
```

### Updating

```bash
git pull
docker compose up -d --build
```

Existing data in `envvault_data` is untouched by a rebuild.

### Switching databases later

You can move from the local embedded database to PostgreSQL or Turso
Cloud at any point by adding the relevant variables to `.env` and
restarting (`docker compose up -d`). EnvVault falls back to the local
database with a logged warning if the configured remote database is
unreachable at startup, so a misconfiguration won't take the whole
service down.

### Rotating the Master_Key

See the "Master_Key rotation procedure" section in the
[README](./README.md#master_key-rotation-procedure) — it's a manual,
verify-before-you-discard-the-old-key procedure, not a single command.

## 9. Troubleshooting

- **`master_key_configured: false` in `/healthz`** — `MASTER_KEY` isn't
  set in the container's environment. Check `.env` is in the same
  directory as `docker-compose.yml` and that `docker compose up` picked
  it up (`docker compose config` prints the resolved environment).
- **Container exits immediately on startup** — usually a malformed
  `MASTER_KEY` (wrong length/encoding). Check the container logs
  (`docker compose logs envvault`) for the fatal startup error.
- **Data disappears after a restart** — confirm you're not passing `-v`
  to `docker compose down` (that removes named volumes) and that
  `envvault_data` still exists (`docker volume ls`).
- **Can't reach the Admin_UI from outside the host** — check your
  firewall/security group allows inbound traffic on the reverse proxy's
  port (443/80), not the container's directly-exposed port (8080), which
  should ideally not be open to the public internet at all once a proxy
  is in front of it.
