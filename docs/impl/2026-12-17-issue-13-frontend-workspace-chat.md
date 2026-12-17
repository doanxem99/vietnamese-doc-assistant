# Issue 13: Frontend workspace, upload, chat, and citations UI

## Goal

Build the Vietnamese phase 1 workspace experience: create a workspace, upload files with status, ask questions, stream answers, and open cited source passages.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #13.

## Files

| Path | Responsibility |
|---|---|
| `apps/web/app/globals.css` | Theme tokens, focus rings, selection, scrollbar, reduced motion |
| `apps/web/app/layout.tsx` | Vietnamese document language, metadata |
| `apps/web/app/page.tsx` | Workspace, upload, chat, and citation client experience |
| `apps/web/lib/api.ts` | Typed API client, SSE parser, upload helper |
| `apps/web/components/WorkspaceSidebar.tsx` | Workspace creation, file list, upload, status, retry |
| `apps/web/components/ChatPanel.tsx` | Question form, streaming answer, error/empty/loading states |
| `apps/web/components/CitationPanel.tsx` | Numbered citations and source passage viewer |
| `docs/impl/2026-12-17-issue-13-frontend-workspace-chat.md` | This implementation record |

## Direction contract

THESIS: A compact evidence workbench that refuses dashboard ornament and keeps the document answer, its citations, and the source passage in one continuous reading surface. OWN-WORLD: Cool paper-white workspace, ink-blue text, teal action accent, amber status for processing, thin rules, tabular numerals, no decorative cards. STORY: The user creates a workspace, uploads files, asks in Vietnamese, reads a streamed answer, and opens the exact source passage. FIRST VIEWPORT: A slim top bar with product name and workspace control; below, a left file rail, central conversation, and right source panel on desktop, stacking on narrow screens. FORM: Operate workbench; code-led; seed: none (pinned: compact, responsive, evidence-first). FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance.

## Tasks

1. [x] Build typed API client and SSE parser with tests or typecheck coverage.
2. [x] Build workspace/upload/file-status UI with loading, failed, retry, and empty states.
3. [x] Build chat stream UI and citation/source panel with keyboard access.
4. [x] Run lint, typecheck, format, build, impeccable detector/audit, and responsive checks; iterate to 90/100.
5. [ ] Review and record results.

## Verification results

- `npm run lint`, `npm run typecheck`, `npm run format:check`, and `npm run build` pass.
- Impeccable detector (`impeccable detect --json apps/web`) returns no findings.
- Self-audit score: 19/20 (95/100) — Accessibility 4, Performance 4, Theming 4, Responsive 3, Implementation Integrity 4. No P0/P1 findings. Residual P2: rendered screenshot capture was not available in this environment; responsive behavior was verified through Tailwind breakpoints and layout constraints.
- UI uses tokenized colors only, 44px primary controls, 24px minimum citation targets, labels, focus-visible outlines, live regions, and reduced-motion support.
- PRODUCT.md and DESIGN.md record the inferred product truth and built design system.

## Accepted risks and shortcuts

- Upload status uses polling instead of websockets.
- Citation panel renders the structured citation payload from the stream; no separate source-file viewer yet.
- Visual verification uses local build and browser tooling where available; screenshots are not committed.
