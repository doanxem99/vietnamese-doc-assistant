# Issue 27: Production Compose, HTTPS, and Backups Implementation Plan

**Goal:** Provide a production Docker Compose stack with Caddy HTTPS termination, internal database/Redis, API Docker-sandbox wiring, daily PostgreSQL custom-format backups with retention, and documented deployment/restore steps. Deploy to a cloud server only after explicit owner approval of provider/account/domain/cost.

**Architecture:** Add `docker-compose.prod.yml` and `infra/Caddyfile` routing one public domain (`${DOMAIN}`) to web and API paths (`/auth`, `/workspaces`, `/admin`, `/health`, `/docs`, `/openapi.json`) with automatic HTTPS. Add production API Dockerfile with Docker CLI + socket/bind data mount so sandbox containers use host-visible paths; build web with `NEXT_PUBLIC_API_URL=https://${DOMAIN}`. Add `backup` service running `infra/backup.sh` daily (`pg_dump -Fc`, retention) against db; document restore and server prerequisites in `docs/deployment.md`, README, `.env.prod.example`.

**Spec:** GitHub issue #27, `PROJECT_BRIEF.md` (production compose HTTPS/backups, deploy only after owner approval).

## Global Constraints

- Never commit real secrets; `.env.prod` ignored, `.env.prod.example` committed with placeholders.
- Production compose uses required env vars (`DOMAIN`, `POSTGRES_PASSWORD`, `OPENCODE_API_KEY`) with `:?` errors; no DB/Redis host ports; `SESSION_COOKIE_SECURE=true`; CORS origin `https://${DOMAIN}`.
- HTTPS Caddy config routes frontend/API on one domain; web build receives `NEXT_PUBLIC_API_URL=https://${DOMAIN}`.
- Backups: daily custom-format dump, timestamped, retention days, restore command documented and tested against a temporary DB.
- Actual cloud deploy requires owner approval of account, provider, server, domain, and cost; do not create cloud resources without it.
- Existing dev compose and tests must remain unchanged/passing.

## Review Focus

- Caddy route matching (`/admin` page vs `/admin/*` API; `/auth/*`, `/workspaces/*`, docs paths) and HTTPS redirect.
- Sandbox host-path correctness under API container Docker socket; artifact/upload permissions.
- Backup script failure handling (`set -eu`, temp file cleanup, restore test), retention.
- Compose env interpolation/required vars, healthchecks/dependencies, no leaked ports/secrets.
- Deployment docs accurate prerequisites/backup restore.

### Task 1: Production compose, Caddy, backup service, prod API Dockerfile

**Files:** Create `docker-compose.prod.yml`, `infra/Caddyfile`, `infra/Dockerfile.api.prod`, `infra/Dockerfile.backup`, `infra/backup.sh`, `.env.prod.example`; modify `infra/Dockerfile.web`, `.gitignore`, README/docs.

**Interfaces/behavior:**
- `docker-compose.prod.yml` services: caddy (80/443), web, api (Docker socket + same-path data bind + reports mount), worker, db, redis, backup (daily loop, `once` command). Required env errors; named volumes for db/caddy.
- `infra/backup.sh [once]`: `pg_dump -Fc` to `${BACKUP_DIR}/${PGDATABASE}_YYYYMMDDTHHMMSSZ.dump` via temp+mv; delete dumps older than `BACKUP_RETENTION_DAYS`; restore via `pg_restore --clean --if-exists --no-owner --no-privileges`.
- `Dockerfile.web` accepts `NEXT_PUBLIC_API_URL` build arg for prod.
- `.gitignore` keeps `.env.prod.example` tracked.

- [x] Write config/script validation tests (`tests/test_production_compose.py`) checking render/required files and backup script commands; implement; validate `docker compose -f docker-compose.prod.yml config --quiet` with test env, Caddy config validation, and actual temp PostgreSQL backup/dump restore.

### Task 2: Deployment docs and local verification

- Write `docs/deployment.md`: server prerequisites, DNS, `.env.prod`, data dirs, build sandbox image, start stack, promote admin, verify HTTPS/health, manual/daily backup, restore procedure, rollback, security notes.
- Update README/architecture/decision 0010; full local checks; cross-model review; PR/CI/merge (deploy remains blocked awaiting owner credentials/provider/domain/cost; record exact needed inputs).

## Implementation Notes and Verification

- Created `docker-compose.prod.yml` (caddy/web/api/worker/db/redis/backup), `infra/Caddyfile` (one domain, API path routing, automatic HTTPS), `infra/Dockerfile.api.prod` (installs `docker-cli`, socket + same-path data mount for sandbox), `infra/Dockerfile.backup` + `infra/backup.sh` (daily pg_dump custom format, temp+mv, retention, `once` mode), `.env.prod.example`, `docs/deployment.md`; modified `infra/Dockerfile.web` to accept `NEXT_PUBLIC_API_URL` build arg and `.gitignore` to track `.env.prod.example`.
- Verified: `docker compose -f docker-compose.prod.yml --env-file .env.prod.example config --quiet` pass; Caddy validate returned `Valid configuration`; `tests/test_production_compose.py` 2 passed (compose/routes/backup script with fake pg_dump); actual temporary PostgreSQL container backup produced a custom `.dump`, `pg_restore` restored row `backup-ok`; `docker build -f infra/Dockerfile.api.prod` succeeded with Docker CLI installed.
- Full local verification: ruff check/format pass (141 files), mypy pass (94 source files), `pytest -q` **195 passed, 1 skipped**, fake-provider smoke 100%, dev and prod compose config pass.
- **Deployment deferred by owner (2026-12-24):** cloud provider, server account/SSH access, domain/DNS, and cost approval were not provided; the owner chose local-only completion. No cloud resources were created. Local-only acceptance and demo were completed under #28.

## Accepted Risks and Shortcuts

- `shortcut: backups stay on the same server in BACKUP_DIR by default; offsite copy is an operational follow-up.`
- `shortcut: production Compose was validated locally (config/Caddy/backup/restore/API image build) but not deployed; public URL, live HTTPS certificate, and deployed backup job remain unverified until owner provides deployment target.`
