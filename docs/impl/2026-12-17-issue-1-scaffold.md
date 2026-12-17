# Issue 1: Scaffold monorepo, tooling, Docker Compose base, and CI

## Goal

Create a working monorepo baseline with Python and Next.js tooling, a base Docker Compose stack, environment examples, and a CI workflow that runs lint, type checks, and unit tests.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #1.

## Files

| Path | Responsibility |
|---|---|
| `pyproject.toml` | Python 3.12 project metadata, dependencies, ruff, mypy, pytest configuration |
| `apps/api/main.py` | FastAPI application with health endpoint |
| `apps/worker/main.py` | Background worker entry point placeholder |
| `core/__init__.py` and `core/*/__init__.py` | Package boundaries for the brief's core modules |
| `tests/test_health.py` | API health endpoint test |
| `apps/web/` | Minimal Next.js 16, TypeScript, Tailwind CSS app with health route |
| `infra/Dockerfile.api` | API container image |
| `infra/Dockerfile.worker` | Worker container image |
| `infra/Dockerfile.web` | Web container image |
| `docker-compose.yml` | Base web, api, worker, db, and redis services |
| `.env.example` | Documented non-secret environment settings |
| `.github/workflows/ci.yml` | CI for Python checks, web checks, and compose validation |
| `.gitignore` | Ignore secrets, dependencies, build output, and root runtime data while keeping `evals/data` trackable |

## Interfaces

- `GET /health` returns HTTP 200 with JSON `{"status": "ok"}`.
- `GET /api/health` in the web app returns HTTP 200 with JSON `{"status": "ok"}`.
- Worker entry point: `python -m apps.worker.main`.

## Tasks

1. [x] Add failing API health test, run it red, then implement the FastAPI health endpoint and run it green.
2. [x] Add Python project configuration and package boundaries.
3. [x] Add Next.js web app with ESLint, Prettier, TypeScript, Tailwind CSS, and health route; verify lint, typecheck, and build.
4. [x] Add Dockerfiles, base Compose stack, `.env.example`, and fix `.gitignore` for `evals/data`.
5. [x] Add GitHub Actions CI workflow.
6. [x] Run full verification, review, and record results.

## Verification results

- Python: `ruff check .`, `ruff format --check .`, `mypy apps core tests`, and `pytest -q` pass (1 test passed).
- Web: `npm run lint`, `npm run typecheck`, `npm run format:check`, and `npm run build` pass.
- Compose: `docker compose config --quiet` passes.
- Ignore rules: `.env` is ignored; `evals/data/example.py` is not ignored.

## Notes

- `httpx2` is used in the dev dependencies because Starlette's `TestClient` now deprecates `httpx`.
- Next.js rewrote `tsconfig.json` to add `.next/dev/types/**/*.ts` and set `jsx` to `react-jsx`; the file was formatted with Prettier.
- `apps/worker/main.py` remains a placeholder loop until ingestion lands in issue #7.

## Review

- Cross-model review found 1 P0 and 4 P1 findings. All were fixed:
  - Web runner image now uses Next.js standalone output and copies the standalone server and static assets.
  - Added `evals/data/.gitkeep` so the `evals/` layout exists and stays trackable.
  - Added worker and web health checks in `docker-compose.yml`.
  - CI compose job now builds images and starts the stack with health checks.
- P2/P3 findings were reported only: `httpx2` is used by Starlette's `TestClient`; `.dockerignore` excludes tests by design; local default Postgres password is documented as dev-only; `next-env.d.ts` is kept for now.

## Accepted risks and shortcuts

- Docker daemon is not required for `docker compose config`; service startup is verified later when the stack has real behavior.
- The worker is a placeholder until ingestion lands in a later issue.
- Web health route is a minimal scaffold; the real UI lands in later UI issues.
