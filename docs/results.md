# Phase 1 Evaluation Results

- Date: 2026-12-17
- Commit: `ed8cd1f`
- Provider: `opencode-go`
- Split: `test`
- Questions: 15
- Runs per question: 3

| Metric | Result | Phase 1 target | Status |
|---|---:|---:|---|
| Accuracy | 28.9% | 70.0% | FAIL |
| Citation correctness | 42.9% | 80.0% | FAIL |
| Refusal accuracy | 16.7% | 80.0% | FAIL |
| Stability | 20.0% | 60.0% | FAIL |
| Cost | 59518.1 tokens/question | Record only | RECORDED |
| Latency | 40.38s | Under 30s | FAIL |

Total tokens: 2678314
Total cost: 0.0

## Missed targets

- accuracy 28.9% below target 70.0%
- citation_correctness 42.9% below target 80.0%
- refusal_accuracy 16.7% below target 80.0%
- stability 20.0% below target 60.0%
- latency 40.38s exceeds target 30.00s
