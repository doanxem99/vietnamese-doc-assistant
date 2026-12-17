# Issue 12: Evaluation runner and phase 1 results

## Goal

Run the 60-question evaluation 3 times per question, compute phase 1 metrics on the held-back test split, add a deterministic 10-question CI smoke evaluation, and record real phase 1 results in `docs/results.md`.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #12.

## Files

| Path | Responsibility |
|---|---|
| `evals/metrics.py` | Answer grading, metric aggregation, targets, Markdown report rendering |
| `evals/run.py` | Evaluation runner, fake provider, real OpenCode runner, CLI, report writing |
| `tests/test_eval_metrics.py` | Grader and metric calculation tests |
| `tests/test_eval_runner.py` | 3-run aggregation, report formatting, fake smoke tests |
| `.github/workflows/ci.yml` | 10-question deterministic smoke evaluation step |
| `.gitignore` | Ignore generated `evals/reports/` |
| `docs/results.md` | Actual phase 1 evaluation results with commit and date |

## Interfaces

- `grade_answer(question_type, expected_answer, actual_answer) -> bool`
- `EvalRunner(question_runner, citation_lookup).run(questions, runs=3, metadata=...) -> EvalReport`
- `FakeQuestionRunner` deterministic provider for CI smoke.
- CLI: `python -m evals.run --provider fake --limit 10 --runs 1` for CI.
- CLI: `python -m evals.run --provider opencode --split test --runs 3 --write-results-doc docs/results.md` for real phase 1 results.

## Metrics

- Accuracy: share of runs graded correct (numbers within 0.5%, text and mixed role keywords checked).
- Citation correctness: share of cited passages matching the question's expected source file/page; missing citation counts as one incorrect passage for source-required questions.
- Refusal accuracy: share of unanswerable runs with the exact refusal answer.
- Stability: share of questions correct in all 3 runs.
- Cost: average tokens per question run.
- Latency: median seconds per question run.
- Targets: accuracy 70%, citation correctness 80%, refusal accuracy 80%, stability 60%, median latency under 30s.

## Tasks

1. [ ] Write failing tests for grading, metric aggregation, 3-run stability, report rendering, and fake smoke runner.
2. [ ] Implement metrics, runner, fake provider, and CLI until tests pass.
3. [ ] Add CI smoke step and run real phase 1 evaluation on the held-back split.
4. [ ] Record actual numbers and known limitations in `docs/results.md`.
5. [ ] Run full verification, review, and record results.

## Verification

- `.venv/bin/python -m pytest -q` passes with Docker, PostgreSQL/pgvector, and Redis.
- `.venv/bin/python -m ruff check .`, `ruff format --check .`, and `mypy apps core evals tests` pass.
- Fake smoke evaluation runs 10 questions with no API key and produces a report.
- Real phase 1 test-split numbers in `docs/results.md` come from an actual run with date and commit.

## Accepted risks and shortcuts

- Grading is deterministic rather than an LLM judge: expected numbers use 0.5% tolerance and mixed-answer approver keywords must appear.
- Real evaluation ingests the synthetic workspace directly into PostgreSQL/storage rather than through the HTTP upload endpoint.
- The held-back split has 15 questions; 3 runs each means 45 agent runs.
