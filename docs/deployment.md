# Production deployment

**Status (2026-12-24):** the owner deferred cloud deployment; no cloud resources, accounts, domains, or costs were created. Production Compose, Caddy config, backup/restore, and the production API image were validated locally. A live public deployment remains pending if the owner later approves a provider, server, domain, and cost.

Production runs one Docker Compose stack (`docker-compose.prod.yml`) on a single Linux server. Caddy terminates HTTPS for one public domain and routes API paths to FastAPI and everything else to Next.js. PostgreSQL and Redis stay on the internal Compose network; a backup container writes daily custom-format database dumps to the host backup directory.

## Prerequisites

- Linux server with Docker Engine and the Compose plugin (for example Ubuntu 24.04), at least 2 GB RAM and 20 GB disk.
- A domain name whose `A`/`AAAA` DNS record points to the server public IP.
- Inbound TCP 80 and TCP/UDP 443 open on the server firewall; no direct public ports for API, web, PostgreSQL, or Redis.
- An OpenCode API key and the production environment file `.env.prod` copied from `.env.prod.example`.
- Explicit owner approval for the cloud provider, server account, domain, and cost before provisioning.

## Prepare the server

```bash
sudo mkdir -p /srv/vda/data /srv/vda/backups /srv/vda/app
sudo chown -R "$USER":"$USER" /srv/vda
# copy or clone the repository into /srv/vda/app
cd /srv/vda/app
cp .env.prod.example .env.prod
# edit .env.prod: DOMAIN, POSTGRES_PASSWORD (URL-safe), OPENCODE_API_KEY
```

Build the sandbox image on the host (the API container launches sandbox containers through the mounted Docker socket):

```bash
docker build -f infra/Dockerfile.sandbox -t vda-sandbox:local .
```

The API container and host must see the same absolute `DATA_DIR` path (default `/srv/vda/data`) so sandbox bind mounts resolve. Keep `DATA_DIR` and `BACKUP_DIR` absolute. `evals/reports` is mounted read-only into the API container for the admin dashboard.

## Start and verify

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.prod ps
curl -fsS https://your-domain.example/health
curl -fsSI https://your-domain.example/login
curl -sS -w '\nHTTP %{http_code}\n' https://your-domain.example/workspaces
```

The `/workspaces` request without a session must return HTTP 401 JSON from FastAPI, not an HTML 404 from Next.js.

Caddy obtains and renews the TLS certificate automatically once DNS points at the server and ports 80/443 are reachable. Public sign-up is closed in production (`SIGNUP_ENABLED=false`). Create the first account (or reset any password and end that user's sessions) with the operator command:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod exec api \
  python -m apps.api.accounts create-user --email you@example.com \
  --password 'replace-with-strong-password' --admin
docker compose -f docker-compose.prod.yml --env-file .env.prod exec api \
  python -m apps.api.accounts reset-password --email you@example.com \
  --password 'new-strong-password'
```

After creating an admin account, open `https://your-domain.example/login` and sign in, then `/admin`. Caddy has the fixed `172.30.0.10` address on the `172.30.0.0/24` `backend` network and overwrites `X-Forwarded-For` with `{remote_host}`. The API runs with `--proxy-headers` default loopback-only forwarded trust, so uvicorn leaves Caddy as the peer; the app trusts forwarded client IPs only from `TRUSTED_PROXY_IPS=172.30.0.10` and reads the rightmost valid header entry. Caddy limits request bodies to 25 MB; the app enforces login/sign-up rate limits per client IP, 30 questions per user per UTC day, 2 running questions per user and 20 total, 4,000-character questions, and 12,000-character `read_pages` results. Caddy does not add rate limiting.

Optional: load the synthetic sample workspace through the public API:

```bash
python -m evals.load_sample --api-base-url https://your-domain.example \
  --email sample@example.local --password 'replace-with-sample-password'
```

## Backups

The `backup` service runs `pg_dump --format=custom` immediately at startup and every `BACKUP_INTERVAL_SECONDS` (default 86400 = daily). Dumps are written to `${BACKUP_DIR}/${POSTGRES_DB}_YYYYMMDDTHHMMSSZ.dump`; files older than `BACKUP_RETENTION_DAYS` (default 14) are removed. Files are written to a temporary `.tmp` name and moved into place only after a successful dump.

Manual backup:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm backup once
docker compose -f docker-compose.prod.yml --env-file .env.prod logs --tail=20 backup
```

Restore into a running database (stop API/worker first if replacing live data; replace `/srv/vda/backups` if you changed `BACKUP_DIR`):

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod stop api worker
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm --no-deps \
  -v /srv/vda/backups:/backups:ro --entrypoint sh db -c \
  'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -h db --clean --if-exists --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB" /backups/<dump-file>.dump'
docker compose -f docker-compose.prod.yml --env-file .env.prod start api worker
```

The dump directory is mounted into a one-off `db`-image container that connects to the `db` service with the service credentials. Test restore on a temporary database before relying on a backup:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod exec db \
  createdb -U app restore_test
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm --no-deps \
  -v /srv/vda/backups:/backups:ro --entrypoint sh db -c \
  'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -h db --no-owner --no-privileges -U "$POSTGRES_USER" -d restore_test /backups/<dump-file>.dump'
```

## Operations and rollback

- Update: `git pull`, then `docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build`.
- Logs: `docker compose -f docker-compose.prod.yml --env-file .env.prod logs -f api worker caddy`.
- Rollback: check out the previous commit and run the same `up -d --build`; database migrations are additive and idempotent (`IF NOT EXISTS`), but restore the latest dump if a migration must be reverted.
- Do not commit `.env.prod`, uploaded customer files, or database dumps. Only synthetic data is allowed in the repository.
- Production requires `SESSION_COOKIE_SECURE=true` (set by `docker-compose.prod.yml`) and HTTPS access through Caddy.
- Redis has no password and is reachable only on the internal `backend` network; never publish its port. Docker socket access is limited to the API container for sandbox containers.
