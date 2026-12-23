# 0009: Admin evaluation dashboard from report files

## Decision

Expose `GET /admin/evaluation-runs` for authenticated users with `users.is_admin = true`; return parsed summaries and averages from `EVAL_REPORTS_DIR/*/report.json`. Compose mounts `./evals/reports` read-only at `/app/evals/reports`. Add `/admin` page and show the admin nav link only for admins.

## Why

- Existing evaluation runner already emits complete deterministic JSON reports; reading them avoids duplicating report-write logic in the API and keeps historical reports immutable.
- Server-side admin check prevents non-admin/unauth access even if the page is reached directly.
- Parsing/aggregation in `core/evaluation_reports.py` is pure and testable; malformed or missing report directories fail closed to empty/skipped entries.

## Consequences

- Production/dashboard deployments must provide/mount the reports directory with `report.json` files; in a fresh checkout without reports the page shows an empty state.
- Admin accounts are promoted by updating `users.is_admin` in PostgreSQL; no admin self-service UI is added.
- Averages are simple unweighted means of per-report metrics (not pooled over individual question runs).
