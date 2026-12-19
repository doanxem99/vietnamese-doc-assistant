# Phase 1 fix 1 evaluation results

- Date: 2026-12-18
- Commit: `62f8f0e`
- Provider: `opencode-go`
- Split: `dev`
- Questions: 45
- Runs per question: 3

| Metric | Result | Phase 1 target | Status |
|---|---:|---:|---|
| Accuracy | 86.7% | 70.0% | PASS |
| Citation correctness | 76.8% | 80.0% | FAIL |
| Refusal accuracy | 100.0% | 80.0% | PASS |
| Stability | 82.2% | 60.0% | PASS |
| Cost | 20579.7 tokens/question | Record only | RECORDED |
| Latency | 15.11s | Under 30s | PASS |

Total tokens: 2778262
Total cost: 0.0

## Missed targets

- citation_correctness 76.8% below target 80.0%

## Breakdown

| Question type | Runs | Correct | Citations correct / total |
|---|---:|---:|---:|
| Document lookup | 33 | 18 | 18 / 33 |
| Calculation | 33 | 32 | not scored |
| Mixed | 45 | 43 | 45 / 49 |
| Unanswerable | 24 | 24 | not scored |

Median tool calls from `agent_traces`: calculation 1, mixed 3, combined calculation/mixed 2.5 (target <= 4, PASS).

## Notes

This dev-split run evaluated tasks 1-6 from `docs/phase1-fix-plan.md` before the
citation prompt was tightened in commit `83fe2c2`. The test split was not run for
this report.

The only missed target was citation correctness:

- The 15 document-lookup runs for generated invoice questions refused because
  local Tesseract OCR is not installed.
- Four mixed runs cited an extra contract page for background effective-date text.
  They accounted for the four failed citation slots beyond the invoice refusals.

OpenCode Go returned `cost_usd = 0.0` for these subscription calls; token counts
are recorded instead.
