# Issue 89: Current file versions and user deletion controls

**Goal:** NFC-normalize uploads, ask before replacing same-name files and delete the old version only after the new one is queued, add file/conversation/workspace DELETE with ownership checks and disk cleanup, resolve only ready newest files, and mount only spreadsheets in `run_python`.

**Plan:** Issue #89 (Phase 3 fix task 6, reviewed at `9754239`). Owner default: ask, then replace old version.

**Files:** `apps/api/routes/workspaces.py`, `core/repository.py`, `core/storage.py`, `core/retrieval/tools.py`, `core/agent/tools.py`, `apps/web/lib/api.ts`, `apps/web/app/page.tsx`, `apps/web/components/WorkspaceSidebar.tsx`, `apps/web/components/ConversationHistory.tsx`, tests, implementation record.

**Verification:** targeted pytest for workspace/retrieval/phase1 e2e/api deletion + replacement + isolation; ruff/format/mypy; web lint/tsc/prettier; CI green; cross-model review before PR.

**Accepted risks:** deleting a file removes its chunks and disk copies while saved answer citation JSON remains readable; replacing deletes old row/files after new upload queued.

## Implementation Notes and Verification

- Upload NFC-normalizes names, returns 409 on duplicate unless `replace=true`, and removes old file row/assets after new upload is queued; storage deletes only safe relative assets and prunes empty dirs.
- DELETE routes for file, conversation (messages/run logs/artifact dirs), workspace (DB cascade + upload/artifact dirs) with ownership checks; `_resolve_file` uses only ready files, newest first; `run_python` mounts only xlsx/csv files.
- UI upload confirms replacement, adds confirmed delete controls for files/conversations/workspace, and hides retry when not retryable.
- Targeted pytest (workspace API, phase1 e2e, retrieval tools) 23 passed; ruff/format/mypy pass; ESLint/tsc/prettier pass. CI and cross-model review pending.
