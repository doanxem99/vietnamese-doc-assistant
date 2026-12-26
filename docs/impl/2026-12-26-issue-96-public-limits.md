# Issue 96: Public limits before launch

**Goal:** Close public sign-up by default in production with operator account creation/reset, rate-limit auth and daily questions in Redis, cap concurrent questions, move app auth/body checks into middleware before body read, cap question/read_pages sizes, cap sandbox output and flags, and correct docs.

**Plan:** Issue #96 (Phase 3 fix task 13, reviewed at `9754239`). No paid model calls or cloud resources.

**Files:**
- `apps/api/config.py`: signup toggle, auth rate-limit/quota settings, request body limit, trusted proxy IPs.
- `apps/api/limits.py`: Redis rate limiter (fixed windows, running-question ZSET slots, daily quota), client IP extraction.
- `apps/api/middleware.py`: short-connection session guard + Content-Length guard before body read.
- `apps/api/dependencies.py`: reuse middleware current user; expose limiter dependency.
- `apps/api/main.py`: install middleware, limiter lifecycle, close limiter on shutdown.
- `apps/api/routes/auth.py`: closed-signup 403, per-IP login/signup 429, Redis limiter.
- `apps/api/routes/workspaces.py`: 4,000-char question, short pre-stream auth/setup, running-question 2/user and 20 total, daily quota, single streaming DB connection.
- `apps/api/accounts.py`: operator CLI `create-user`/`create` and `reset-password` (resets password, deletes all user sessions).
- `core/repository.py`: update password and delete all user sessions helpers.
- `core/retrieval/tools.py`: cap `read_pages` result at 12,000 chars with continue note.
- `core/sandbox/runner.py`: stream output with ~1 MB cap, stop container, `--ulimit fsize`, `--log-driver none`.
- `infra/Dockerfile.api.prod`, `docker-compose.prod.yml`, `infra/Caddyfile`: `--proxy-headers` trusted only to Caddy fixed IP, `SIGNUP_ENABLED=false`, `request_body max_size 25MB`, Caddy/proxy network.
- `README.md`, `docs/architecture.md`, `docs/deployment.md`: document actual limits and operator commands; remove false proxy rate-limit/hardening claims.
- `docs/decisions/0015-public-limits-and-proxy-trust.md`: decisions.
- Tests: `tests/test_limits.py`, update `tests/test_retrieval_tools.py`, `tests/test_sandbox.py`, `tests/test_production_compose.py`, existing auth/streaming expectations.

**Operational interfaces:**
- `python -m apps.api.accounts create-user --email EMAIL --password PASSWORD [--admin]`
- `python -m apps.api.accounts reset-password --email EMAIL --password PASSWORD`
- Settings: `signup_enabled`, `max_request_bytes` (25 MiB), `login_rate_limit` (10 / 15 min), `signup_rate_limit` (10 / hour), `question_daily_limit` (30 / UTC day), `trusted_proxy_ips` (`127.0.0.1,::1,testclient`; production `172.30.0.10`).
- Limits: running questions 2/user and 20 total (`429`); question 4,000 chars (`422`); `read_pages` 12,000 chars; sandbox output 1 MiB, fsize 1 MiB.

**Accepted risks / `shortcut:` limits:**
- `shortcut: rate counters use fixed Redis windows keyed by UTC day and request IP; no token-bucket smoothing.`
- `shortcut: running-question slots are Redis ZSET entries with a 300s TTL; a killed API may hold slots until TTL prune.`
- `shortcut: production trusts X-Forwarded-For only from Caddy's fixed 172.30.0.10 Compose address; changing the prod network requires updating both Compose and uvicorn flags.`
- `shortcut: sitemap not applicable; sandbox fsize cap 1 MiB may reject very large chart files created by run_python.`

## Tasks

- [x] Closed signup setting + production default + operator accounts CLI with session reset.
- [x] Redis rate limits for login/signup per IP, correct proxy client IP, two proxy clients counted separately.
- [x] Daily question quota per user.
- [x] Running question limits 2/user, 20 global with clear 429 messages; one held DB connection while streaming; auth check uses short connection closed before stream.
- [x] Middleware rejects missing/invalid session and oversized Content-Length before body read; Caddy body 25 MB.
- [x] Question 4,000-char validation and `read_pages` 12,000-char cap with note.
- [x] Sandbox output streamed with 1 MB cutoff, container stopped, `--ulimit fsize`, `--log-driver none`.
- [x] Docs/decision record updated; targeted/full tests, ruff/mypy, CI, cross-model review.

## Implementation Notes and Verification

- `apps/api/config.py`: added `signup_enabled`, `max_request_bytes=25 MiB`, login/signup limits and windows (10 per 15 min / 10 per hour), `question_daily_limit=30`, `trusted_proxy_ips` default loopback/testclient, env parsing (`SIGNUP_ENABLED`, `TRUSTED_PROXY_IPS`, etc.).
- `apps/api/limits.py`: Redis Lua fixed-window counters and running-question ZSET slots (2/user, 20 global, 300s stale TTL); `client_ip` trusts `X-Forwarded-For` only from configured proxy IPs. Choices recorded in decision 0015.
- `apps/api/middleware.py`: pure ASGI guard rejects missing session cookies (401) and `Content-Length > max_request_bytes` (413) without calling `receive` (body not read); runs inside CORS.
- `apps/api/accounts.py`: operator CLI `create-user`/`create` and `reset-password`; repository adds `update_user_password` and `delete_sessions_for_user`.
- `apps/api/routes/auth.py`: signup closes 403 before validation; signup rate check counts valid unique creations before creating (atomic Lua); login consumes an atomic fixed-window attempt (successful logins do not reset the IP counter) before password verification and returns 429 with Vietnamese message when exceeded.
- `apps/api/limits.py`: client IP uses rightmost valid `X-Forwarded-For` entry only when peer is a trusted proxy; Caddy overwrites XFF with `{remote_host}`, and prod uvicorn runs `--proxy-headers` with default loopback-only trust so it does not rewrite Caddy's peer.
- `apps/api/routes/workspaces.py`: question validator caps stripped text at 4,000 chars; ask endpoint authenticates via a short connection (closed before streaming), verifies workspace/conversation on another short setup connection, acquires running slot, enforces daily quota after conversation lock, releases slot on errors/close, and keeps one streaming connection. Question endpoint returns 429 running/daily messages.
- `core/retrieval/tools.py`: `_limit_page_texts` caps total `read_pages` text at 12,000 chars with continuation note; removed dead tail branch.
- `core/sandbox/runner.py`: command adds `--log-driver none` and `--ulimit fsize=1048576:1048576`; `run_python` uses `Popen` with threaded capped readers (1 MiB combined), kills/removes container on output cap or timeout, preserves timeout/stdout/stderr behavior.
- Infra/docs: Caddy `request_body max_size 25MB` and `header_up X-Forwarded-For {remote_host}`; prod API `--proxy-headers` (loopback-only forwarded trust); prod compose `SIGNUP_ENABLED=false`, `TRUSTED_PROXY_IPS=172.30.0.10`, fixed `backend` subnet and Caddy `172.30.0.10`; README/architecture/deployment corrected to state actual limits and operator commands; decision 0015 added.
- Review fixes (2026-12-26): trusted-proxy client IP uses rightmost XFF entry, Caddy overwrites XFF, uvicorn no longer trusts Caddy's forwarded headers (so no leftmost rewrite bypass); login rate-limit check+increment atomic via Lua and not reset on success; invalid env integers fall back to defaults; endpoint-level global running-slot 429 message test added; middleware simplified to cookie presence/Content-Length checks so question auth uses one short DB connection before streaming; dead cache/dead branches removed.
- Verification: targeted new/affected tests passed; full local suite (with localhost port forward to test DB/Redis) `288 passed, 1 skipped`; `ruff check`/`ruff format --check` pass; `mypy apps core evals tests` passes; `docker compose -f docker-compose.prod.yml config` valid.
