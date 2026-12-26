# 0016: Backups include files, retention is disclosed, and stale sandbox copies are cleaned

## Context

Production backups held only the PostgreSQL database, so restoring an empty stack lost uploaded files, cleaned copies, charts and artifacts. Deleted accounts could reappear from 14-day backups while the privacy page promised permanent deletion. The privacy page used technical storage/provider terms without stating plain-language recipients or retention. Crash-left `_sandbox_data` copies of user files stayed under the artifact root. The deployment docs understated minimum memory (2 GB) while a 19 MB CSV export drove the API near 1 GB and production services had no memory limits.

## Decision

- `infra/backup.sh` keeps writing the custom-format database dump and also writes `${PGDATABASE}_${timestamp}_data.tar.gz` beside it from a read-only `/data` mount (`BACKUP_DATA_DIR`, default `/data`), containing `uploads` and `artifacts`. Both use temporary names, move on success, and share `BACKUP_RETENTION_DAYS` (default 14).
- `docs/deployment.md` documents restoring both the database dump and data archive, copying backups to another machine, leaving/re-creating a 4 GB minimum server, per-service memory limits, and deleting a restored account again if it was deleted after the backup.
- `apps/web/app/privacy/page.tsx` is rewritten in plain Vietnamese for shop staff: what is stored, who receives it (outside AI provider OpenCode Go), how long it stays (live until deleted; automatic backups up to 14 days; restored account must be deleted again), then technical names at the end. `/account` delete confirmation states the 14-day backup retention; upload button has a line and link saying file content goes to the outside AI provider.
- `clear_sandbox_staging` removes `artifacts/_sandbox_data` on API startup and on account deletion to purge crash-left copies of user files.
- Production Compose sets memory limits: caddy 128m, web 256m, api 1536m, worker 768m, db 768m, redis 128m, backup 128m (about 3.7 GB total, leaving headroom on the 4 GB minimum server).

## Consequences

- Backups are complete for single-server restore but still stay on the same server by default; operators should copy `${BACKUP_DIR}` to another machine for disaster recovery. Backup archives snapshot files separately from the database dump and are not transactionally consistent with concurrent writes.
- Clearing all `_sandbox_data` on account deletion could remove staging copies for another user's in-flight calculation; the calculation can be retried.
- Deleted-account data remains in older backups until retention removes it, and restored backups can reintroduce it until deleted again; this is now stated on the privacy page and delete dialog.
