# Issue 16: Analyse phase 1 failures and record breakdown

## Goal

Record a cause-based failure breakdown from the phase 1 held-back evaluation in `docs/results.md`.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #16.

## Files

- `docs/results.md`: added Phase 1 failure analysis table and causes.
- `docs/impl/2026-12-17-issue-16-phase1-failure-analysis.md`: this record.

## Analysis source

Phase 1 report at `evals/reports/phase1-test/report.json` and database `agent_traces` for commit `745cb4e`, 15 held-back questions × 3 runs.

## Results

- Document lookup: 12/12 correct, 0 limit hits.
- Calculation: 1/12 correct, 11/12 limit hits.
- Mixed: 3/15 correct, 12/15 limit hits.
- Unanswerable: 6/6 correct, 0 limit hits.
- Main cause: over-exploration of tools before `final_answer`, amplified by earlier sandbox filename/openpyxl issues, plus over-citation and high token/latency cost.

## Verification

- Breakdown counts match the actual report.
- Document states date and commit of the analysed run.
- No evaluation data or results were invented.
