# 0015: Public limits, closed signup, and proxy trust

## Context

The Phase 3 review found the app was unsafe to expose publicly: anyone could create an account and spend model budget, repeated wrong passwords were not limited, oversized uploads were spooled to disk before auth checked the session, many concurrent questions could exhaust connections/workers, and README/architecture claimed production proxy hardening/rate limiting that did not exist. Sandbox output was collected unbounded in memory.

## Decision

- Production Compose hardcodes `SIGNUP_ENABLED=false`; `POST /auth/signup` returns 403 with a clear Vietnamese message. Operators use `python -m apps.api.accounts create-user` and `reset-password`; password reset deletes all sessions for that user.
- Redis fixed-window counters: login and sign-up per client IP (defaults 10 per 15 minutes and 10 per hour), daily questions per user (default 30 per UTC day). Running questions are tracked in Redis ZSETs with a 300-second stale-slot TTL: 2 per user and 20 total, returning 429 with clear messages.
- Pure ASGI guard middleware rejects missing session cookies (401) and `Content-Length` above 25 MB (413) before the body is read. Caddy sets `request_body { max_size 25MB }`. Upload endpoints keep the 20 MB file limit.
- Production Compose gives the `backend` network `172.30.0.0/24`, Caddy fixed `172.30.0.10`, and the prod API runs `uvicorn --proxy-headers` with default loopback-only forwarded trust (so uvicorn does not rewrite the peer), while the app trusts `X-Forwarded-For` only from `TRUSTED_PROXY_IPS=172.30.0.10`. Caddy overwrites `X-Forwarded-For` with `{remote_host}`, and `client_ip` uses the rightmost valid header entry, so rotating spoofed header values cannot create separate rate-limit buckets.
- Login attempts are counted atomically in Redis (including successful attempts; they do not reset the IP counter). The question endpoint checks the session token on a short connection closed before streaming, verifies workspace/conversation on another short connection, and holds only one connection during streaming. Questions are capped at 4,000 characters; `read_pages` returns at most 12,000 characters per result with a continuation note.
- Sandbox output is read in threads with a ~1 MiB combined cap; exceeding it stops and removes the container. Sandbox commands add `--log-driver none` and `--ulimit fsize=1048576:1048576`.

## Consequences

- Caddy only provides TLS, routing, and request body size; rate/concurrency limits are app-level Redis counters and work behind Caddy because it forwards client IPs to the trusted proxy address.
- Fixed-window limits are approximate at window boundaries and use UTC days; killed API processes can hold running-question slots until the TTL prune.
- Existing files/docs must use the operator command instead of public signup on production. Email verification and emailed password reset remain unimplemented.
