# Issue 92: Small-screen usability, feedback persistence and Markdown answers

**Goal:** Restore Tailwind control typography (remove global `font: inherit`, 12px minimum), make desktop sidebar scroll with a minimum-height file section and collapsible create form, move mobile chat first with files/history behind a button and question box pinned, open sources as focused mobile sheet, auto-scroll answers unless user scrolls up, Enter send / Shift+Enter newline with IME guard and retained input focus, render safe Markdown (bold/lists/tables/citation buttons), save feedback on first click with negative-only note field and return feedback in history, and show usage only to admins.

**Plan:** Issue #92 (Phase 3 fix task 9, reviewed at `9754239`). Owner default from plan: token/cost/model line admin-only. Operate-surface refinement following PRODUCT.md/DESIGN.md; no new dependencies.

**Files:** `apps/web/app/globals.css`, `apps/web/app/page.tsx`, `apps/web/components/WorkspaceSidebar.tsx`, `ConversationHistory.tsx`, `ChatPanel.tsx`, `CitationPanel.tsx`, `AnswerFeedback.tsx`, `Answer*/AuthForm/page` 12px cleanup, `apps/web/lib/api.ts`, `core/models.py`, `core/repository.py`, backend tests, implementation record, PR screenshots.

**Verification:** Backend failing-first test for feedback fields in conversation history + targeted pytest; ruff/format/mypy; web ESLint/tsc/Prettier; Impeccable detector + audit (no P0/P1); screenshots at 1440x900, 1366x641, 375x812; CI green; cross-model review before PR.

**Accepted risks:** lightweight Markdown parser supports bold, flat ordered/unordered lists and pipe tables only (no raw HTML, links or nested structures); feedback note only available for negative rating; usage still returned by API but not rendered for non-admins.

## Implementation Notes and Verification

- `globals.css`: removed unlayered `font: inherit` rule so Tailwind size/weight utilities apply; replaced all `text-[11px]` occurrences with `text-xs` (>=12px).
- Desktop sidebar now scrolls (`overflow-y-auto`), file section has `min-h-[24rem]`, conversation list no longer has an inner scroll cap, create-workspace form sits behind a 32px toggle button (`aria-expanded`/`aria-controls`); 1366x641 verification showed upload button and last file reachable by sidebar wheel.
- Below 1024px: page uses `h-dvh` grid with chat first, sidebar hidden behind `Tài liệu & lịch sử` button and rendered as an overlay with backdrop/close/reset scroll; question form is pinned at bottom (375x812: form bottom 812, submit computed 14px/600, no horizontal overflow).
- Citation panel on mobile opens as bottom sheet (`max-h-[72dvh]`), focuses heading `h2` (`tabIndex=-1`), provides backdrop/close and restores prior focus; desktop retains static third column.
- ChatPanel pins scroll to new question/streaming answer while user is at bottom, stops tracking when user scrolls up (64px threshold); Enter sends, Shift+Enter newline, IME composing guarded; textarea stays enabled/focused while asking.
- Markdown renderer parses bold (`**`), flat unordered/ordered lists and pipe tables with alignment into React elements; citation markers stay buttons in paragraphs/list/table cells; no `dangerouslySetInnerHTML` and no new dependency.
- Feedback saves immediately on rating click; note field + save-note button appear only for `-1`; backend `ConversationMessage` now joins `feedback` on `run_id` and returns `feedback_rating`/`feedback_note`; reload restored negative rating + note in browser check. Usage line rendered only when `user.is_admin`; non-admin browser check confirmed hidden.
- Backend tests: feedback history test failing-first then green; history + feedback API suites 7 passed; ruff/format/mypy pass. Web: build, ESLint, tsc, Prettier pass (Node 22.14); Playwright browser checks for feedback persistence, admin-only usage, Enter/Shift+Enter, focus while asking, auto-scroll and scroll-up suppression, source sheet focus, Markdown/no raw HTML all passed.
- Impeccable detector on changed source returned `[]`; CDP rendered detector returned only advisory `flat-type-hierarchy` (12/14/16px compact hierarchy, no P0/P1). Manual audit: Accessibility 3/4, Performance 3/4, Theming 4/4, Responsive 3/4, Implementation Integrity 4/4 (17/20, no P0/P1).
- Screenshots committed under `docs/impl/screenshots/issue-92/` (1440x900, 1366x641, 375x812, 375x812 source sheet) and attached to PR.
