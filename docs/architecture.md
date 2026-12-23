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

1. **Upload**: `POST /workspaces/{id}/files` validates extension, 20 MB limit, and basic file signature; stores the file under a UUID path; inserts a `files` row; enqueues a Redis job.
2. **Ingestion**: worker marks the file processing, parses PDF/DOCX with OCR fallback for image-only pages when Tesseract is available, or profiles XLSX/CSV, normalizes Vietnamese numbers/dates, chunks documents by section with page numbers, embeds chunks, and stores chunks/profile in one transaction. Failures roll back chunks and mark the file failed with a reason. Spreadsheet profiling detects problems such as mixed formats; clean CSVs are created only after explicit confirmation (`POST /workspaces/{id}/files/{file_id}/clean`) while the original upload stays unchanged.
3. **Question**: `POST /workspaces/{id}/questions` streams SSE events. The agent calls document tools and `run_python`, then `final_answer`.
4. **Verification**: citations must exist in this run's search results; artifacts must be run ids from this run's `run_python`; numbers must appear in cited text or `run_python` output. One correction round is allowed.
5. **Evidence**: SSE emits `answer_delta`, `citations`, `artifacts`, `done`, or `error`. The frontend renders citations and collapsible code/chart panels.

## Data model

`users`, `sessions`, `workspaces`, `files`, `chunks`, `conversations`, `messages`, `feedback`, `run_logs`, `agent_traces`.

- Every workspace-owned query filters by `workspace_id`.
- `chunks.embedding` is an untyped pgvector vector to allow model swaps.
- `files.profile` stores spreadsheet schema summaries.
- `chunks.needs_ocr` marks image-only pages whose OCR text is unavailable or failed.

## Retrieval

Hybrid retrieval combines pgvector cosine similarity with PostgreSQL full-text search (`simple` config) using reciprocal rank fusion. Search results include chunk id, file id/name, page number, section, truncated text, score, and OCR flag. Search passages are truncated to 1,000 characters; `read_pages` returns full page text.

Tools: `list_files`, `search_documents`, `read_pages`, `describe_table`, `run_python`, `final_answer`. `search_documents` is capped at 2 calls per question run.

## Agent

Hand-written tool-calling loop with temperature 0, at most 12 tool calls, 2 `search_documents` calls, and 120 seconds per question, `run_python` retries up to 3 times, citation/number verifier, refusal rule, and persisted run logs/traces. Workspace file summaries are cached per process up to 64 entries, keyed by workspace and file-state fingerprint (file count, latest update, max page).

## Sandbox

Each `run_python` call launches a fresh container with no network, read-only root, non-root uid 10001, read-only `/data` with original workspace filenames, writable `/output`, CPU/memory/pids limits, 30-second timeout, stdout truncation to 1,200 chars, and cleanup after completion or timeout.

## Security notes

- No authentication yet; phase 3 adds email login, sessions, history, and data deletion.
- File paths use generated UUIDs; artifact serving rejects symlinks and path escapes.
- Uploads are limited to 20 MB and four extensions with basic signature checks.
- Uploaded file text is treated as data; agent system prompt forbids following instructions found in files.
- The API container does not yet run sandbox containers in Docker Compose; local evaluation runs the sandbox runner on the host with Docker access. Deployment wiring is tracked in phase 3.

## Evaluation

`evals/run.py` grades answers deterministically: numbers within 0.5%, mixed-answer role keywords, and exact refusal. It reports accuracy, citation correctness, refusal accuracy, stability, tokens, and median latency. CI runs a deterministic 10-question fake-provider smoke evaluation without an API key.
