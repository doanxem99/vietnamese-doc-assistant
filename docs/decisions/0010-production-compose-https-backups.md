# 0010: Single-server production Compose, Caddy HTTPS, and daily backups

## Decision

Use one production Compose file (`docker-compose.prod.yml`) with Caddy as the public HTTPS reverse proxy, web/API/worker/PostgreSQL/Redis on an internal network, and a dedicated backup service. One public `${DOMAIN}` serves both frontend and API paths; `NEXT_PUBLIC_API_URL=https://${DOMAIN}` is passed as a web build arg. Production API image includes Docker CLI and mounts the Docker socket plus an absolute host/container-shared `DATA_DIR` so sandbox containers can bind workspace files. Backups run `pg_dump --format=custom` daily with retention and documented `pg_restore` restore steps.

## Why

- Caddy gives automatic certificates and HTTP-to-HTTPS redirects with a small config and no separate certificate-renewal job.
- Same-origin API routing keeps session cookies simple and avoids exposing a second public API hostname.
- The sandbox runner needs Docker access and host-visible upload/artifact paths; installing Docker CLI in the prod API image and using the same absolute data path on host and container makes `run_python` work after deployment.
- `pg_dump` custom format plus timestamped files and retention is simple, portable, and testable without adding backup infrastructure.

## Consequences

- Deployment still requires a server with Docker, a DNS record for `DOMAIN`, ports 80/443 open, and explicit owner approval of provider/account/cost.
- Backups are stored on the same server by default; copy them offsite for disaster recovery.
- Caddy's certificate/data volumes should be preserved across restarts to avoid re-issuing certificates.
