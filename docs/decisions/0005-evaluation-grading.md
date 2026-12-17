# 0005: Deterministic evaluation grading

## Decision

Grade evaluation answers deterministically: exact refusal for unanswerable questions, expected numbers within 0.5% tolerance, and required role keywords for mixed approval answers. Report on the held-back 15-question split with date and commit.

## Why

Deterministic grading avoids extra judge-model cost and variance and makes every reported number reproducible from `evals/reports/` and the question set.

## Consequences

The grader is stricter about citation precision than a human judge: citing extra non-source passages lowers citation correctness. Phase 1 results missed several targets and are recorded with causes in `docs/results.md`.
