# Issue 11: Streaming question API and one-command sample workspace loader

## Goal

Expose the agent through a streaming question endpoint with structured citations and artifacts, and add a one-command sample workspace loader documented in the README.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #11.

## Files

| Path | Responsibility |
|---|---|
| `apps/api/config.py` | Add `artifact_root` and `sandbox_image` settings |
| `apps/api/dependencies.py` | Add lazy LLM, embedder, and sandbox runner dependencies |
| `apps/api/main.py` | Allow injecting LLM/embedder/sandbox in `create_app` |
| `apps/api/routes/workspaces.py` | Add `GET /workspaces` and `POST /workspaces/{id}/questions` SSE endpoint |
| `core/repository.py` | Add `list_workspaces` |
| `evals/load_sample.py` | Generate data, create/reuse workspace, upload files, wait for ingestion |
| `tests/test_streaming_api.py` | SSE event contract, structured citations/artifacts, workspace isolation |
| `tests/test_load_sample.py` | Loader upload, reuse, polling, and error tests |
| `README.md` | Quick start and loader command |

## API

- `GET /workspaces` -> list of workspaces.
- `POST /workspaces/{workspace_id}/questions` with `{"question": "...", "conversation_id": null}` -> `text/event-stream`.
- SSE events in order:
  - `answer_delta` with `{"text": "..."}` chunks whose concatenation is the final answer.
  - `citations` with `{"citations": [{"chunk_id", "file_id", "file_name", "page_number", "section", "text"}]}` resolved within the workspace.
  - `artifacts` with `{"artifacts": [{"run_id": "..."}]}`.
  - `done` with run metadata and verifier result.
  - `error` with `{"message": "..."}` if the run fails.

## Loader

- `python -m evals.load_sample` uses `API_BASE_URL` (default `http://localhost:8000`).
- Generates the synthetic corpus if missing, creates or reuses the sample workspace, uploads missing files, waits for all files to finish, and exits nonzero on failure.
- Running it again reuses the workspace and skips already-uploaded filenames.

## Tasks

1. [x] Write failing tests for SSE event order/payloads, structured citations/artifacts, workspace isolation, missing workspace 404, and loader upload/reuse/polling/error paths.
2. [x] Implement API dependencies, routes, loader, and README until tests pass.
3. [x] Run full verification, review, and record results.

## Verification results

- `.venv/bin/python -m pytest -q`: 104 passed, 1 skipped (live LLM opt-in) with Docker, PostgreSQL/pgvector, and Redis.
- `.venv/bin/python -m ruff check .`, `ruff format --check .`, and `mypy apps core evals tests` pass.
- SSE tests parse the stream and assert answer deltas, structured citations with file/page/text, artifact run ids, and done metadata.
- Workspace isolation test proves an empty workspace stream does not expose another workspace's chunk data and missing workspace returns 404.
- Loader tests prove 14-file upload, workspace reuse without duplicate uploads, and upload failure reporting.
- README documents the one-command loader and quick start.

## Accepted risks and shortcuts

- The streaming endpoint emits the final answer in chunks after the agent run completes; true token-level streaming can wrap the loop later.
- Artifacts in the stream are referenced by run id; detailed file listing and download endpoints land with the frontend work.
- Real sandbox execution from inside the API container still needs Docker socket/path wiring in deployment; tests inject a fake sandbox runner.
