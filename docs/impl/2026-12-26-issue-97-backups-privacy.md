# Issue 97: Backups and deletion match what the app promises

**Goal:** Back up uploaded files/artifacts with database dumps, disclose backup retention on privacy and delete UI, rewrite privacy page for shop staff with outside-provider disclosure near upload, clean `_sandbox_data` on API start/account deletion, and document 4 GB minimum server with per-service memory limits.

**Plan:** Issue #97 (Phase 3 fix task 14, reviewed at `9754239`). No cloud resources or paid calls.

**Files:** `infra/backup.sh`, `docker-compose.prod.yml`, `docs/deployment.md`, `apps/web/app/privacy/page.tsx`, `apps/web/app/account/page.tsx`, `apps/web/components/WorkspaceSidebar.tsx`, `core/sandbox/runner.py`, `apps/api/main.py`, `apps/api/routes/auth.py`, `README.md`, `docs/architecture.md`, decision 0016, tests.

**Verification:** backup archive/restore/retention tests; privacy/account/upload copy checks; staging cleanup tests on startup and account deletion; compose memory limits and read-only data mount checks; web lint/typecheck/format/build; full pytest; CI; cross-model review.

**Accepted risks:** backup file archive is not a transactional snapshot with the DB dump; deleting `_sandbox_data` on account deletion can remove another in-flight user's staging copy; backups remain on the same server until an operator copies them elsewhere; old backups retain deleted account data until retention expires.

## Implementation Notes and Verification

- `infra/backup.sh` writes database dump and `${PGDATABASE}_${timestamp}_data.tar.gz` (uploads/artifacts from read-only `/data`) via temp files, same retention, and fails cleanly when data dir is missing.
- `docker-compose.prod.yml` backup mounts `${DATA_DIR}:/data:ro`, sets `BACKUP_DATA_DIR=/data`, and sets per-service `mem_limit` (caddy 128m, web 256m, api 1536m, worker 768m, db 768m, redis 128m, backup 128m).
- `clear_sandbox_staging` in `core/sandbox/runner.py` removes `artifacts/_sandbox_data`; called in API lifespan and after account deletion in `delete_account_endpoint`.
- Privacy page rewritten for shop staff with plain-language storage/recipient/retention sections and a final technical-details section; account delete dialog states 14-day backup retention and re-delete after restore; upload control includes outside-AI-provider line and privacy link.
- Deployment docs updated to 4 GB minimum, service memory table, backup archive/restore both/copy to another machine, and deleting restored accounts again; README/architecture updated; decision 0016 added.
- Verification: targeted tests `25 passed`; full local suite `292 passed, 1 skipped`; `ruff check`/`ruff format --check`/`mypy` pass; web ESLint/tsc/Prettier/Next build pass; impeccable detector on privacy/account/sidebar returned `[]`; `docker compose -f docker-compose.prod.yml config` valid with memory limits; manual restore check created backup with real PostgreSQL dump + tar archive, restored into empty temp DB and data dir, and verified account login hash, workspace, file bytes, chunk text, citation message, and chart PNG.
