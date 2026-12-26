# Issue 86: Verifier rules and unverified-answer notice

**Goal:** Fix number verification for Vietnamese/Python formats, use only successful Python stdout as evidence, accept question/citation metadata numbers, require signs for negative results, and expose a notice in chat, reload history, and DOCX/PDF exports when verification still fails after retry.

**Plan:** Issue #86 (Phase 3 fix task 3, reviewed at `9754239`).

**Files:**
- `core/agent/verifier.py`: new numeric parsing/comparison rules and `UNVERIFIED_ANSWER_NOTICE`.
- `core/agent/loop.py`: successful-run-only evidence, question passed to verifier.
- `core/agent/self_check.py`: pass question through.
- `core/repository.py`, `core/models.py`: expose `verifier_passed` and `limit_reached` with messages.
- `core/export.py`, `apps/api/routes/workspaces.py`: export notice in DOCX/PDF.
- `apps/web/lib/api.ts`, `apps/web/app/page.tsx`, `apps/web/components/ChatPanel.tsx`: show amber notice in chat and after reload; done payload stores limit flag.
- Tests: verifier table rows, agent evidence, history/export notice, UI mapping.

**Verification:**
- targeted pytest for verifier, agent loop, export API, streaming API, history API, prompts; ruff/format/mypy; web lint/tsc/prettier; CI python/web/compose green; cross-model review before PR.

**Accepted risks:** recorded known limit: checker compares numbers, so a real number from the wrong clause can still pass. Existing stored messages without verifier result show no notice.

## Implementation Notes and Verification

- `verify_answer` now uses the plan's vi/en number parser, question/citation metadata numbers, successful-run stdout only, list-number ignoring, negative wording, scale/percent tolerance, and 0.5% decimal-evidence tolerance. All 11 table rows are parametrized tests in `tests/test_verifier.py`.
- `list_messages` exposes `verifier_passed` and `limit_reached`; assistant messages store verifier fields; DOCX/PDF exports print `UNVERIFIED_ANSWER_NOTICE` only when failed and not limit fallback; ChatPanel shows the amber notice; page restores it after reload.
- Targeted final run: verifier + agent loop + history + streaming API tests pass; combined earlier subset 64 passed; ruff/format/mypy pass; ESLint/tsc/prettier pass. Cross-model review and CI pending on PR.
- Recorded known limit in decision/issue: checker compares numbers, so a real number from the wrong clause still passes.
