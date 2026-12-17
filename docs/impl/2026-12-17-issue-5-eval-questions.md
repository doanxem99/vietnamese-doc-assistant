# Issue 5: Build the 60-question evaluation set with a held-back split

## Goal

Create the Vietnamese 60-question evaluation set as validated JSONL in `evals/questions`, grounded in the synthetic documents and spreadsheets, with a 15-question held-back test split.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #5.

## Files

| Path | Responsibility |
|---|---|
| `evals/questions/__init__.py` | Package boundary |
| `evals/questions/schema.py` | Pydantic question schema, JSONL loader, and set validation |
| `evals/questions/questions.jsonl` | Committed 60-question evaluation set |
| `evals/data/generate_questions.py` | Deterministic generator for the JSONL file |
| `evals/data/generate_spreadsheets.py` | Expose pure sales, expense, and inventory row builders for reference calculations |
| `evals/data/generate_documents.py` | Export document page constants used by question sources |
| `tests/test_eval_questions.py` | Schema, counts, split, source, grounding, and determinism tests |

## Interfaces

- `Question` fields: `id`, `type`, `question`, `expected_answer`, `source_file`, `source_page`, `reference_calculation`, `split`.
- `Question.type` is one of `document_lookup`, `calculation`, `mixed`, `unanswerable`.
- `Question.split` is `dev` or `test`.
- `REFUSAL_ANSWER = "Không tìm thấy thông tin này trong tài liệu của bạn"`.
- `load_questions(path) -> list[Question]`.
- `validate_question_set(questions) -> None`.
- `generate_questions() -> list[Question]`.
- `write_questions(path, questions) -> None`.

## Set composition

- 15 document lookup questions: payment terms, discount tiers, supplier MOQ/price validity, policy returns/leave, and totals from the 5 scanned invoices.
- 15 calculation questions: sales, expenses, inventory, quarterly revenue, and best revenue month.
- 20 mixed questions: 12 customer-quarter discount calculations plus 8 expense-approval calculations.
- 10 unanswerable questions with the exact refusal answer and no source.
- 15 held-back questions assigned deterministically by ID; 45 dev questions.

## Tasks

1. [x] Write failing tests for the committed JSONL, counts, split, source rules, source page validity, answer grounding, schema rejection, and determinism.
2. [x] Implement schema, generator, and reference row helpers until tests pass.
3. [x] Generate the committed `questions.jsonl` and run full verification.
4. [ ] Review and record results.

## Verification results

- `.venv/bin/python -m pytest -q`: 33 passed, 1 skipped (live LLM opt-in).
- `.venv/bin/python -m ruff check .`, `ruff format --check .`, and `mypy apps core evals tests` pass.
- `evals/questions/questions.jsonl` has 60 valid lines: 15 document lookup, 15 calculation, 20 mixed, 10 unanswerable; 15 test split, 45 dev.
- Document lookup answers appear on cited text pages; all source files and page numbers exist.
- Generator output is byte-identical across runs and matches the committed JSONL.
- Fixed percent formatting so contract discount tables and expected answers include `%` (for example `6%`).

## Accepted risks and shortcuts

- Questions about the 5 scanned invoices are expected to fail until phase 2 OCR lands.
- The held-back split is enforced by convention and tests; prompt tuning must use only the dev split.
- Discount mixed questions apply the contract's monthly discount tiers to quarterly revenue as stated in the question.
