# Issue 91: Upload feedback, switching races and URL selection

**Goal:** Keep upload errors visible, upload each selected file independently with client type/size checks and summary, ignore stale workspace/conversation responses using refs/request ids, and restore workspace/conversation ids from the URL on reload.

**Plan:** Issue #91 (Phase 3 fix task 8, reviewed at `9754239`). No new dependencies, routes or visual direction; Operate-surface fix following PRODUCT.md/DESIGN.md.

**Files:** `apps/web/app/page.tsx`, `apps/web/components/WorkspaceSidebar.tsx`, `apps/web/lib/api.ts` (abort rethrow), tests if feasible (no web test runner in repo), implementation record.

**Verification:** VS Code checks: ESLint, `tsc --noEmit`, Prettier; CI web build/lint/typecheck/format; cross-model review before PR. Manual/static review of upload loop, ref guards, URL sync.

**Accepted risks:** URL uses `workspace` and `conversation` query params with `history.replaceState`; invalid/deleted ids fall back to first workspace/fresh chat. Upload pre-check mirrors backend 20 MB and PDF/DOCX/XLSX/CSV limits.

## Implementation Notes and Verification

- `refreshFiles`/initial files load no longer clear `sidebarError`; errors clear only at action start. Upload loop validates each file locally (extension, empty, 20 MB), handles each independently, asks on 409/replace, and reports `Đã tải N/M tệp.` plus per-file failure reasons; alert preserves line breaks.
- Added `selectedWorkspaceIdRef` kept in sync via `setSelectedWorkspace`; `refreshFiles`, `refreshConversations`, all ask stream callbacks/catch/finally and conversation delete guard on workspace/controller identity. Workspace switch/create aborts active answer via `AbortController` (added signal pass-through and AbortError rethrow), clears selection, and allows immediate next question.
- Conversation fetch uses monotonic request id (`loadConversation`) so stale responses/catches cannot apply under a newer selection or workspace.
- URL sync uses `workspace` and `conversation` params via `history.replaceState`; initial load restores a valid workspace and loads its conversation from URL, falling back to first workspace/fresh chat for stale ids.
- Web ESLint, `tsc --noEmit`, Prettier check pass; Impeccable detector on changed files returned `[]`. Local Next build not run (known Turbopack sandbox issue); CI build/lint/typecheck/format cover it. No web unit test runner exists in repo.
- Cross-model review P1s fixed: upload summary now always shows `Đã tải N/M tệp.` (success as `role="status"` notice, failures as `role="alert"` with per-file reasons); selecting a conversation clears old messages before loading. Re-checks + detector clean.
- Reported P2/P3 only (not fixed): workspace delete/retry/clean/export post-async setters partially unguarded; URL read after workspace list load; theoretical/new-ask finally race; extension-only pre-check.
