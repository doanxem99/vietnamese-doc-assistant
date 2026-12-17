# Issue 14: Frontend spreadsheet analysis, code/chart panel, and refusal UI

## Goal

Render calculation answers with charts, a collapsible Python code/result panel, mixed answer evidence, and a distinct honest-refusal state.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #14.

## Files

| Path | Responsibility |
|---|---|
| `apps/api/routes/workspaces.py` | Enrich artifact stream events with code/stdout/files and serve workspace-scoped artifacts |
| `apps/web/lib/api.ts` | Artifact file types and API URL helper |
| `apps/web/components/ChatPanel.tsx` | Chart rendering, collapsible code/result panel, refusal styling |
| `tests/test_streaming_api.py` | Artifact payload and artifact-serving isolation tests |
| `docs/impl/2026-12-17-issue-14-analysis-panels.md` | This implementation record |

## Direction contract

THESIS: Evidence stays attached to the answer: chart, code, result, and citations share one compact reading column. OWN-WORLD: Same cool paper, ink, teal action, amber status, thin rules, and tabular numerals as issue #13. STORY: A user reads the number, checks the chart, opens the collapsible Python panel, and sees a plain refusal when files lack the answer. FIRST VIEWPORT: Same three-column workbench; analysis content appears under the assistant answer without opening a modal. FORM: Operate workbench; code-led; seed: none (pinned: compact, responsive, evidence-first). FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance.

## Tasks

1. [x] Add artifact-serving API route with workspace and path safety tests.
2. [x] Enrich stream artifact payload with code, stdout, and files.
3. [x] Add chart, collapsible code/result panel, and refusal UI states.
4. [x] Run web checks, impeccable detector/audit, review, and record results.

## Verification results

- Backend: `ruff`, `mypy`, and `pytest tests/test_streaming_api.py` pass; artifact endpoint serves workspace-scoped files and rejects traversal, symlink, and other-workspace access.
- Web: `npm run lint`, `npm run typecheck`, `npm run format:check`, and `npm run build` pass.
- Impeccable detector returns no findings; self-audit remains 19/20 (95/100) with no P0/P1.
- Assistant answers now show chart images when artifact files are images, a native `<details>` panel with Python code, stdout, stderr, and file list, and a distinct amber refusal block with the exact Vietnamese message.

## Accepted risks and shortcuts

- Chart images load from the API artifact URL; no download button yet.
- Artifact files are returned as run-relative paths from the sandbox result.
