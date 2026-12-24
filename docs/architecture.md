# Architecture

## Services

Docker Compose runs:

- `web`: Next.js, TypeScript, Tailwind CSS frontend.
- `api`: Python 3.12 FastAPI app with SQL migrations and SSE streaming.
- `worker`: Python background worker consuming Redis ingestion jobs.
- `db`: PostgreSQL 16 with pgvector.
- `redis`: queue for ingestion jobs.
- `sandbox`: ephemeral Docker container launched per `run_python` call from `vda-sandbox:local`; not a long-running service.

## Data flow

All API routes except `/health` and `/auth/signup`, `/auth/login`, `/auth/logout` require a valid `vda_session` cookie. Every workspace route resolves the workspace by `owner_user_id = current_user.id`; foreign workspaces return 404.

1. **Account**: `POST /auth/signup` or `/auth/login` validates an email and hashes the password with stdlib `scrypt`; a random session token is returned as an `HttpOnly`, `SameSite=Lax` cookie while only its SHA-256 hash is stored in `sessions`. Logout deletes the session row and clears the cookie.
2. **Upload**: authenticated `POST /workspaces/{id}/files` validates extension, 20 MB limit, and basic file signature; stores the file under a UUID path; inserts a `files` row; enqueues a Redis job.
3. **Ingestion**: worker marks the file processing, parses PDF/DOCX with OCR fallback for image-only pages when Tesseract is available, or profiles XLSX/CSV, normalizes Vietnamese numbers/dates, chunks documents by section with page numbers, embeds chunks, and stores chunks/profile in one transaction. Failures roll back chunks and mark the file failed with a reason. Spreadsheet profiling detects problems such as mixed formats; clean CSVs are created only after explicit confirmation (`POST /workspaces/{id}/files/{file_id}/clean`) while the original upload stays unchanged.
4. **Question**: authenticated `POST /workspaces/{id}/questions` creates or continues a conversation, saves the user message, streams SSE events, and saves the assistant message with citations, artifacts, and run id. The agent calls document tools and `run_python`, then `final_answer`.
5. **Verification**: citations must exist in this run's search results; artifacts must be run ids from this run's `run_python`; numbers must appear in cited text or `run_python` output. One correction round is allowed.
6. **Evidence**: SSE emits `answer_delta`, `citations`, `artifacts`, `done`, or `error`; `done` includes `conversation_id`. The frontend renders citations, collapsible code/chart panels, and saved conversation history by workspace.
7. **Delete all**: `DELETE /auth/account` locks owned workspace ids, deletes the user row so cascades remove sessions, workspaces, files, chunks, conversations, messages, feedback, run logs, and traces, removes upload/artifact directories, and clears the cookie.

## Data model

`users`, `sessions`, `workspaces`, `files`, `chunks`, `conversations`, `messages`, `feedback`, `run_logs`, `agent_traces`.

- Every workspace-owned query filters by `owner_user_id` for API requests and by `workspace_id` for child records.
- `users.password_hash` stores scrypt hashes; `sessions.token_hash` stores token hashes with expiry timestamps.
- `chunks.embedding` is an untyped pgvector vector to allow model swaps.
- `files.profile` stores spreadsheet schema summaries.
- `chunks.needs_ocr` marks image-only pages whose OCR text is unavailable or failed.
- `conversations` belong to a workspace; `messages` store role, content, citations, artifacts, and optional `run_id`.

## Retrieval

Hybrid retrieval combines pgvector cosine similarity with PostgreSQL full-text search (`simple` config) using reciprocal rank fusion. Search results include chunk id, file id/name, page number, section, truncated text, score, and OCR flag. Search passages are truncated to 1,000 characters; `read_pages` returns full page text.

Tools: `list_files`, `search_documents`, `read_pages`, `describe_table`, `run_python`, `final_answer`. `search_documents` is capped at 2 calls per question run.

## Agent

Hand-written tool-calling loop with temperature 0, at most 12 tool calls, 2 `search_documents` calls, and 120 seconds per question, `run_python` retries up to 3 times, citation/number verifier, refusal rule, and persisted run logs/traces. Workspace file summaries are cached per process up to 64 entries, keyed by workspace and file-state fingerprint (file count, latest update, max page).

## Sandbox

Each `run_python` call launches a fresh container with no network, read-only root, non-root uid 10001, read-only `/data` with original workspace filenames, writable `/output`, CPU/memory/pids limits, 30-second timeout, stdout truncation to 1,200 chars, and cleanup after completion or timeout. Both dev and production Compose mount the Docker socket and host-visible `DATA_DIR` at the same path so the API container can launch sandbox containers with readable workspace files.

## Export

- `GET /workspaces/{workspace_id}/conversations/{conversation_id}/export/{docx|pdf}` generates an attachment containing the conversation title, questions/answers, numbered citations (file, page, section, passage), and embedded image artifacts (charts) resolved from the workspace/run artifact directory.
- `GET /workspaces/{workspace_id}/files/{file_id}/export.xlsx` converts a ready `xlsx` or `csv` file into an XLSX workbook (all sheets preserved for XLSX).
- DOCX uses `python-docx`; PDF uses PyMuPDF with bundled DejaVu fonts for Vietnamese; XLSX uses pandas/openpyxl. All routes require the authenticated workspace owner. Artifact lookups reject symlinks and path escapes.

## Cost and routing

- Each question is classified deterministically before the agent loop: simple lookup/refusal questions use `CHEAP_LLM_MODEL` (default `hy4-flash`), while calculation/mixed/complex questions use `LLM_MODEL` (default `deepseek-v4.1-flash`). Scoring gives +2 for calculation/mixed keywords, +2 for math symbols, +1 for questions longer than 18 tokens, and +1 for multiple question marks; score >= 2 routes to the strong model.
- The routing decision (`difficulty`, `model`, `reason`, `score`, `signals`) is stored with the run in `run_logs.routing_decision`; selected model is stored in `run_logs.model`. Token count, provider cost, and elapsed seconds are summed across all model calls/retries and stored on the run log.
- SSE `done` includes `total_tokens`, `cost_usd`, `total_seconds`, `model`, and `routing_decision`; conversation history joins `run_logs` so reloaded answers keep those values. The chat panel shows a compact usage line (`token`, `USD`, `giây`, routing label) under each completed assistant answer.

## Admin evaluation dashboard

- `GET /admin/evaluation-runs` requires an authenticated user with `users.is_admin = true` (401 unauth, 403 non-admin) and returns `run_count`, per-run metrics (`accuracy`, `citation_correctness`, `refusal_accuracy`, `stability`, `average_tokens_per_question`, `median_latency_seconds`, `total_tokens`, `total_cost_usd`, `generated_at`, `commit`, split/provider/question counts), and averaged metrics across runs.
- Reports are read from `EVAL_REPORTS_DIR` (default `evals/reports`; Compose mounts `./evals/reports` read-only at `/app/evals/reports`). Malformed report files and missing directories are skipped; an empty state is returned if no reports exist.
- `/admin` Next.js page is visible only to admin accounts; it shows aggregate averages, per-run metric grids, date/commit, and loading/error/empty states. Home navigation shows `Quản trị` only for admins.
- Admin accounts are provisioned by setting `users.is_admin` (documented in README).

## Production deployment

- `docker-compose.prod.yml` runs Caddy HTTPS termination on ports 80/443, web, API, worker, PostgreSQL, Redis on an internal network, and a daily `backup` service; no database/Redis host ports are published.
- `infra/Caddyfile` routes `/auth/*`, `/workspaces/*`, `/admin/*`, `/health`, `/docs*`, and `/openapi.json` to the API and other paths to the web app for one `${DOMAIN}`; Caddy obtains automatic HTTPS certificates.
- `infra/Dockerfile.api.prod` installs Docker CLI; the API mounts `/var/run/docker.sock` and the absolute `DATA_DIR` at the same path as the host so sandbox bind mounts resolve. `infra/Dockerfile.web` accepts `NEXT_PUBLIC_API_URL` at build time.
- `infra/backup.sh` writes daily custom-format PostgreSQL dumps to `BACKUP_DIR`, keeps `BACKUP_RETENTION_DAYS`, and documents `pg_restore`; see `docs/deployment.md` for prerequisites, verification, backup/restore, and rollback.
- Cloud deployment was deferred by owner decision on 2026-12-24: no cloud resources were created, and live public URL, HTTPS certificate, and deployed backup checks remain unverified. Local-only acceptance and demo ran on `http://localhost:3000` after PR #82 wired the Docker sandbox into dev Compose.

## Security notes

- Email/password authentication uses scrypt password hashes, hashed 7-day session tokens in PostgreSQL, `HttpOnly` + `SameSite=Lax` cookies, and `SESSION_COOKIE_SECURE=true` for HTTPS deployments. CORS allows only configured origins and credentials.
- Email verification, password reset, and application-level login rate limiting are not implemented yet; production deployment (#27) should add proxy rate limits.
- Legacy workspaces with `owner_user_id IS NULL` are hidden from all API users rather than migrated destructively.
- File paths use generated UUIDs; artifact serving rejects symlinks and path escapes.
- Uploads are limited to 20 MB and four extensions with basic signature checks.
- Uploaded file text is treated as data; agent system prompt forbids following instructions found in files.
- Public `/privacy` page names local upload/artifact volumes, PostgreSQL/pgvector, and OpenCode Go model settings; `/account` requires a second confirmation before deleting all owned data.
- Dev and production Compose wire API containers to the Docker socket and a same-path host `DATA_DIR` for sandbox execution; sandbox containers stay network-isolated, read-only, non-root, and resource-limited.
- Mounting `/var/run/docker.sock` gives the API container root-equivalent access to the host Docker daemon. Restrict the Docker socket and host access to a trusted local machine or the dedicated production server.
- The API container runs as root, so uploads and artifacts created under the host `DATA_DIR` are root-owned on the host.

## Evaluation

`evals/run.py` grades answers deterministically: numbers within 0.5%, mixed-answer role keywords, and exact refusal. It reports accuracy, citation correctness, refusal accuracy, stability, tokens, and median latency. CI runs a deterministic 10-question fake-provider smoke evaluation without an API key.
