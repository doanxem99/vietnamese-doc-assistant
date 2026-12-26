# Issue 84: Production Caddy routes for workspace collection

**Goal:** Match `/workspaces` as well as `/workspaces/*` in Caddy so authenticated production `GET /workspaces` and `POST /workspaces` reach FastAPI instead of Next.js.

**Plan:** Issue #84 (Phase 3 fix task 1, reviewed at `9754239`).

**Files:**
- `infra/Caddyfile`: add `/workspaces` token to the `@api` matcher.
- `tests/test_production_compose.py`: regression test matching Caddy tokens against API route paths.
- `docs/deployment.md`: start-and-verify step checks `/workspaces` returns 401 JSON.

**Test first:** Add matcher regression test; confirm it fails on the current Caddyfile because `/workspaces` has no matching token.

**Verification:**
- `pytest -q tests/test_production_compose.py`
- `ruff check .`, `ruff format --check .`, `mypy apps core evals tests`
- `docker compose -f docker-compose.prod.yml --env-file .env.prod.example config --quiet`
- CI python/web/compose green; cross-model review before PR.

**Accepted risks:** Caddy token semantics are tested by exact/prefix rule; a future wildcard syntax change must update the test matcher.

## Implementation Notes and Verification

- Added failing matcher test first; it failed on `['/workspaces', '/workspaces']`, then passed after adding `/workspaces` to `infra/Caddyfile`.
- `tests/test_production_compose.py`: 4 passed; `ruff check .`, `ruff format --check .`, `mypy apps core evals tests` passed.
- Production compose config valid; `caddy validate` with `DOMAIN=example.com` returned `Valid configuration`.
- Cross-model review and CI run on PR; full suite in CI.
