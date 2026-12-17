# Issue 15: Phase 1 end-to-end tests, documentation, and acceptance verification

## Goal

Add end-to-end tests for all four question types, document architecture and decisions, and verify phase 1 acceptance with honest results.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #15.

## Files

| Path | Responsibility |
|---|---|
| `tests/test_phase1_e2e.py` | Streaming end-to-end tests for document lookup, calculation, mixed, and unanswerable questions |
| `README.md` | Problem, demo, quick start, results table, links |
| `docs/architecture.md` | Services, data flow, retrieval, agent, sandbox, security, evaluation |
| `docs/decisions/0001..0005` | Short decision records for major choices |
| `docs/impl/2026-12-17-issue-15-phase1-e2e-docs.md` | This implementation record |

## Tasks

1. [x] Add streaming end-to-end tests for all four question types.
2. [x] Write README, architecture, and decision records.
3. [x] Run full checks, review, and record phase 1 acceptance status honestly.

## Verification results

- Backend: `ruff`, `format`, `mypy`, and `pytest` pass; four phase 1 end-to-end tests cover document lookup, calculation, mixed, and unanswerable questions.
- Web: `npm run lint`, `npm run typecheck`, `npm run format:check`, and `npm run build` pass.
- README results match `docs/results.md`; missed phase 1 targets are shown as missed with causes and known limitations.
- Architecture and five decision records describe the actual implementation.
- Phase 1 acceptance is partially met: stack, CI, sample loader, uploads, citations, and refusal work; evaluation targets were missed and recorded honestly for phase 2.

## Accepted risks and shortcuts

- Phase 1 missed accuracy, citation, stability, and latency targets; documented causes point to tool-call efficiency and over-citation, addressed in phase 2.
- Real sandbox execution from inside the API container is still a deployment wiring gap.
