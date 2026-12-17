# Phase 1 Evaluation Results

- Date: 2026-12-17
- Commit: `c04d145`
- Provider: `opencode-go`
- Split: `test`
- Questions: 15
- Runs per question: 3

| Metric | Result | Phase 1 target | Status |
|---|---:|---:|---|
| Accuracy | 40.0% | 70.0% | FAIL |
| Citation correctness | 44.2% | 80.0% | FAIL |
| Refusal accuracy | 33.3% | 80.0% | FAIL |
| Stability | 26.7% | 60.0% | FAIL |
| Cost | 55130.4 tokens/question | Record only | RECORDED |
| Latency | 41.87s | Under 30s | FAIL |

Total tokens: 2480870
Total cost: 0.0

## Missed targets

- accuracy 40.0% below target 70.0%
- citation_correctness 44.2% below target 80.0%
- refusal_accuracy 33.3% below target 80.0%
- stability 26.7% below target 60.0%
- latency 41.87s exceeds target 30.00s
