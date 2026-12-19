# Phase 1 fix plan, round 2

This plan is for a coding agent. It follows `docs/phase1-fix-plan.md`, whose tasks 1 to 6 are merged (pull requests #48 to #60). A review of `main` at `b3b6e82` on 2026-12-19 found the problems below. Work through the tasks in order, one branch and one pull request per task, and finish each task's completion criterion before starting the next.

## Rules that apply to every task

The rules in `docs/phase1-fix-plan.md` ("Rules that apply to every task") and `PROJECT_BRIEF.md` still apply. Two matter most here:

- Ask the owner before every real-model evaluation (`--provider opencode`): it spends tokens.
- **Merge only when CI is green.** Every push to `main` since #48 has failed CI, and the pull requests were merged anyway. Task 1 restores a green `main`; from then on, treat a failing check as a blocker.

## Where things stand

Dev-split results at commit `62f8f0e` (45 questions x 3 runs, recorded in `docs/results_fix_1.md`):

| Metric | Phase 1 (test split) | Fix 1 (dev split) | Target |
|---|---:|---:|---|
| Accuracy | 48.9% | 86.7% | 70% |
| Citation correctness | 42.9% | 76.8% | 80% |
| Stability | 40.0% | 82.2% | 60% |
| Tokens per question | 42,447 | 20,580 | record only |
| Median latency | 34.15 s | 15.11 s | under 30 s |

These two columns come from different splits, and the dev split was also used for tuning, so the dev numbers are optimistic. Phase 1 acceptance is decided by the held-back test split, which has not been run since the fixes.

## Tasks

### Task 1: make CI green again

Files: `pyproject.toml` or `evals/data/generate_documents.py`, `tests/test_generate_documents.py`.

`test_generation_is_byte_reproducible` fails on every CI run since #48: `invoice_HD-2026-001.pdf` differs in size by 2 bytes when the documents are generated twice in the same run. The other 136 tests pass. None of the merged pull requests touched the generator. The likely cause is a dependency upgrade: `pyproject.toml` allows any `pymupdf>=1.24`, and CI installed PyMuPDF 2.2 on the last passing run (#46) and 2.3 on the first failing run (#48). This cause is inferred from the CI logs and has not been reproduced.

1. Reproduce first. Run the test with PyMuPDF 2.2 and with 2.3, and record which version fails.
2. Find the source of the difference. Only the scanned invoices fail; they are built in `_generate_scanned_invoice` (around line 604) by rendering a page to a PNG with `pixmap.tobytes("png")` and inserting it with `insert_image`. `_save_pdf` (line 163) already passes `no_new_id=True` and `reproducible=True`. Check whether the PNG bytes or the saved PDF differ between two calls.
3. Fix the generator so the output is byte-identical on the current PyMuPDF. If that is not possible in a small change, pin `pymupdf` below the breaking version in `pyproject.toml`, add a comment with the reason, and say in the pull request what was tried.
4. The eval documents must stay the same documents: the question set's source pages and expected answers depend on them. Run the full test suite, including `tests/test_eval_questions.py`, after the change.

Completion criterion: the cause is stated in the pull request with the evidence from step 1, `python -m pytest` passes in CI, and the CI run on `main` after the merge is green.

### Task 2: stop the spreadsheet cleaner from changing values silently

Files: `core/ingestion/profiling.py` (`_clean_column`, lines 61 to 136), `tests/test_spreadsheet_profiling.py`.

Two defects, neither visible in eval because sample data holds whole numbers that all parse:

- **Decimals are rounded.** Every parsed number is written as `int(round(parsed_number))` (around line 132), so a text column of Vietnamese decimals such as `12,5` becomes `12`. Keep the value `normalize_vietnamese_number` returns: integers stay integers, decimals stay decimals.
- **Cells that fail to parse stay as text without warning.** A column is cleaned when at least 95% of its cells parse; the remaining cells keep their original text. pandas then reads the whole clean column as text, so sums break or concatenate, and `detected_problems` says nothing. Write unparsed cells as empty values in the clean copy, and add a problem entry that gives the count and up to three example values, for example "Cột Số tiền có 4 ô không đọc được: 'N/A', 'chưa rõ'". Apply the same to date columns.

Completion criterion: a test shows a text column containing `12,5` and `1.200,75` keeps those decimal values in the clean copy. A test shows a column with 96% parseable cells loads from the clean copy as a numeric column in plain `pandas.read_csv`, and its `detected_problems` entry reports the number of unreadable cells. The existing expenses test (clean total equals `sum(row[3] for row in generate_expense_rows())`) still passes. All CI checks pass.

### Task 3: make citation pruning discriminate (optional; do it only if task 4 shows over-citation)

Files: `core/agent/self_check.py` (`_shares_evidence`, line 65), `tests/test_verifier.py`.

`prune_citations` keeps a cited chunk when it shares any number or any content word with the answer. Vietnamese words are split into syllables, so common syllables such as "hợp", "đồng", "khách" and "hàng" match nearly every contract chunk, and pruning almost never removes anything. Four mixed dev runs cited an extra contract page and were not pruned; the prompt change in #60 is what addresses them today.

If the dev run in task 4 still shows citation correctness under 80% once the invoice questions answer, tighten `_shares_evidence`: keep a chunk when it shares a number with the answer, or when it shares at least two consecutive content syllables (a bigram) with it. Keep the existing rule that at least one citation survives.

Completion criterion: a unit test shows that a chunk sharing only single common syllables with the answer is dropped, and a chunk containing the answer's number is kept. All CI checks pass. Skip this task, and say so in the task 4 pull request, if citation correctness on dev is already at 80% or more.

### Task 4: evaluate current `main` on the dev split with OCR working

Files: `docs/results.md`.

The dev run in `docs/results_fix_1.md` used commit `62f8f0e`, before the citation prompt change in #60, so current `main` has never been evaluated. In that run all 15 invoice document-lookup runs refused because Tesseract was not installed on the machine that ingested the sample files (`core/ingestion/ocr.py` falls back when `tesseract` is not on the PATH). Without those runs, accuracy was 117 of 120 and citation correctness 63 of 67.

1. Make OCR available where ingestion runs. `infra/Dockerfile.worker` already installs `tesseract-ocr` and `tesseract-ocr-vie`, so ingest the sample workspace through the worker container, or install Tesseract with the Vietnamese language data locally. Confirm that an invoice file has searchable text after ingestion before running anything else.
2. With the owner's approval, run `python -m evals.run --provider opencode --split dev --runs 3` on current `main`.
3. If a target is missed, find the cause in `agent_traces`, fix it on the dev split (task 3 covers over-citation), and rerun with the owner's approval.

Completion criterion: a dev-split report from a commit on `main` that includes #60, with all 5 invoice questions answered from OCR text and every phase 1 target met, or each missed target listed with its cause from the traces.

### Task 5: run the test split once and record the result

Files: `docs/results.md`, `README.md`.

1. With the owner's approval, run `python -m evals.run --provider opencode --split test --runs 3` once, on the same commit that passed task 4.
2. Add a section to `docs/results.md` with the before-and-after table, the date, and the commit hash on `main`. Keep the phase 1 section. The `--write-results-doc` flag overwrites the whole file, so write the report elsewhere and copy the table in. Fold the dev results from `docs/results_fix_1.md` into the same section or link to that file.
3. Update the results table in `README.md` (the "Results" section, which still shows the phase 1 numbers and commit `745cb4e`, a hash that is not on `main`).
4. State in `docs/results.md` that the expected answers for the mixed discount questions were corrected between the two runs, so the before and after numbers were graded against different ground truth for q031 and q035.

Completion criterion: `docs/results.md` and `README.md` show the test-split numbers from that single run, every number matches the run's `report.json`, and each missed target is listed with its cause. If the test run misses a target, record it as it is; further tuning goes back to the dev split and needs the owner's decision before another test run.
