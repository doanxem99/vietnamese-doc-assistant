# Issue 6: Database schema, upload API, and Redis job queue

## Goal

Add PostgreSQL/pgvector migrations, workspace-scoped file upload and retry APIs, safe local file storage, and Redis ingestion queueing.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #6.

## Files

| Path | Responsibility |
|---|---|
| `apps/api/migrations/001_initial_schema.sql` | Users, sessions, workspaces, files, chunks, conversations, messages, feedback, run logs, traces |
| `core/db.py` | Database connection and idempotent SQL migration runner |
| `core/models.py` | Workspace and file record models shared by API and worker |
| `core/repository.py` | Workspace-scoped database operations |
| `core/storage.py` | Safe local upload storage |
| `core/queue.py` | Redis ingestion job queue |
| `apps/api/config.py` | Environment-backed API settings |
| `apps/api/dependencies.py` | DB, storage, queue, and settings dependencies |
| `apps/api/routes/workspaces.py` | Workspace, upload, file list/get, and retry endpoints |
| `apps/api/main.py` | App factory, lifespan migrations, health endpoint, router wiring |
| `tests/conftest.py` | PostgreSQL and Redis test fixtures |
| `tests/test_database.py` | Migration and pgvector tests |
| `tests/test_workspace_api.py` | Upload validation, queueing, retry, and workspace isolation tests |
| `docker-compose.yml` | Upload volume, localhost DB/Redis test ports |
| `.github/workflows/ci.yml` | PostgreSQL/pgvector and Redis services for Python tests |
| `pyproject.toml` | Add psycopg, redis, python-multipart dependencies |

## API

- `POST /workspaces` -> 201 `Workspace`.
- `POST /workspaces/{workspace_id}/files` multipart `file` -> 201 `FileRecord`.
- `GET /workspaces/{workspace_id}/files` -> list of `FileRecord`.
- `GET /workspaces/{workspace_id}/files/{file_id}` -> `FileRecord` or 404.
- `POST /workspaces/{workspace_id}/files/{file_id}/retry` -> requeues a failed file.
- All file queries include `workspace_id`; another workspace's file returns 404.

## Upload rules

- Allowed extensions: `.pdf`, `.docx`, `.xlsx`, `.csv`.
- Maximum upload size: 20 MB by default, configurable in tests.
- Basic signature checks: PDF starts with `%PDF-`, Office files start with ZIP magic, CSV has no NUL bytes.
- Storage path uses generated UUID names under `UPLOAD_DIR/<workspace_id>/`; user filenames are display metadata only.

## Tasks

1. [x] Add failing tests for migrations, API upload/list/get/retry, validation, workspace isolation, storage, and Redis queueing.
2. [x] Implement database schema, repository, storage, queue, and API routes until tests pass.
3. [x] Wire Compose and CI services for PostgreSQL/pgvector and Redis.
4. [x] Run full verification, review, and record results.

## Verification results

- `.venv/bin/python -m pytest -q`: 42 passed, 1 skipped (live LLM opt-in), with local PostgreSQL/pgvector and Redis.
- `.venv/bin/python -m ruff check .`, `ruff format --check .`, and `mypy apps core evals tests` pass.
- `docker compose config` passes; API container starts healthy, runs migrations, and mounts the uploads volume.
- Integration tests cover schema tables, pgvector extension, idempotent migrations, upload validation, Redis job creation, failed-file retry, and cross-workspace 404 isolation.

## Accepted risks and shortcuts

- Uploads are buffered in memory up to the 20 MB limit; large-scale streaming can replace this later.
- No authentication yet; phase 3 adds user auth and workspace ownership checks.
- The `chunks.embedding` column uses untyped `vector` so embedding model dimensions can change through env; vector index tuning lands later.
