# Issue 17: Self-check pass and verifier hardening

## Goal

Run a deterministic self-check pass on every candidate answer before accepting `final_answer`, catching citation-marker and evidence violations before the user sees them.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #17.

## Files

- `core/agent/self_check.py`: self-check wrapper around verifier plus citation-marker validation.
- `core/agent/loop.py`: use `self_check_answer` instead of direct verifier.
- `tests/test_verifier.py`: self-check marker tests.
- `docs/impl/2026-12-17-issue-17-self-check.md`: this record.

## Behavior

- Runs the existing citation/artifact/number/refusal verifier.
- Rejects `[n]` markers in the answer when no matching citation index exists.
- A failed self-check enters the existing one-round correction flow; no number can pass unless it appears in cited text or executed `run_python` output.

## Verification

- Backend pytest, ruff, format, mypy pass.
- Existing agent retry tests still pass with self-check enabled.
