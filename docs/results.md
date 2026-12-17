# Phase 1 Evaluation Results

- Date: 2026-12-17
- Commit: `745cb4e`
- Provider: `opencode-go`
- Split: `test`
- Questions: 15
- Runs per question: 3

| Metric | Result | Phase 1 target | Status |
|---|---:|---:|---|
| Accuracy | 48.9% | 70.0% | FAIL |
| Citation correctness | 42.9% | 80.0% | FAIL |
| Refusal accuracy | 100.0% | 80.0% | PASS |
| Stability | 40.0% | 60.0% | FAIL |
| Cost | 42446.9 tokens/question | Record only | RECORDED |
| Latency | 34.15s | Under 30s | FAIL |

Total tokens: 1910112
Total cost: 0.0

## Missed targets

- accuracy 48.9% below target 70.0%
- citation_correctness 42.9% below target 80.0%
- stability 40.0% below target 60.0%
- latency 34.15s exceeds target 30.00s

## Known limitations and causes

- The held-back split has 15 questions: 4 document lookup, 4 calculation, 5 mixed, and 2 unanswerable.
- Document lookup passed 12/12 runs and unanswerable questions passed 6/6 runs.
- Calculation passed 1/12 runs and 11/12 hit the 12-tool-call limit; mixed passed 3/15 runs and 12/15 hit the limit. Most calculation/mixed runs spent calls on repeated file inspection, search, and exploratory `run_python` calls before calling `final_answer`.
- Citation correctness is 42.9% because answers often cite several passages while the metric counts only cited passages from the expected source file and page; over-citation lowers the score.
- Median latency and token cost are high for the same reason: 34.15 seconds and 42,446.9 tokens per question on average, with many runs hitting the tool-call limit.
- OpenCode Go returned `cost_usd = 0.0` for these subscription calls; token counts are recorded instead.
- Sandbox fixes discovered during evaluation are included in commit `745cb4e`: workspace files are mounted at `/data` under their original filenames, and `openpyxl` is installed so `pandas.read_excel` works.
- Phase 2 will use these traces for failure analysis and address tool-call efficiency, self-checking, citation precision, and latency.
