# Issue 99: Paid verification evaluation and results record

**Goal:** With explicit owner approval, run the real OpenCode Go dev split (3 runs) then test split (once) after Phase 3 fixes, record before/after numbers and causes in `docs/results.md`, state evaluation-set limitations, and update README/architecture.

**Plan:** Issue #99 (Phase 3 fix task 16). Owner approved paid OpenCode Go evaluation on 2026-12-26.

**Files:** `evals/run.py` (merged in PR #116: pass OCR engine to ingestion), `docs/results.md`, `README.md`, `docs/architecture.md`, this record.

**Verification:** reports from actual recorded runs; `docs/results.md` numbers match report JSON; full CI green.

**Accepted risks:** OpenCode Go reports `cost_usd = 0.0` for subscription calls; token counts recorded. Test split was run once, so its stability metric is not independent. Eval set lacks messy files/follow-up questions/12-contract variety (covered by tests #85/#90/#95). Five scanned invoices are in dev only.

## Implementation Notes and Verification

- First real eval attempt failed ingestion on scanned invoices because `_build_real_runner` did not pass an OCR engine. Fixed in PR #116 (commit `bf692a2` on main) using `create_default_ocr_engine()` matching the worker.
- Ran evaluation inside `vietnamese-doc-assistant-worker:latest` (Tesseract + vie language data, Docker CLI/socket mounted) against fresh `vda_eval` DB and `/tmp/vda-eval` storage on commit `bf692a2`; both runs exited 0.
- Dev 45×3: accuracy 97.8%, citation 100.0%, refusal 100.0%, stability 93.3%, 15,990.5 tokens/question, 15.06s median latency, total tokens 2,158,722, cost 0.0. Three missed runs (q034 run1, q036 run2, q037 run0) had correct values formatted with comma thousands separators, which the deterministic grader could not parse as numbers.
- Test 15×1: accuracy 100.0%, citation 100.0%, refusal 100.0%, stability 100.0% (one run), 14,687.8 tokens/question, 11.78s median latency, total tokens 220,317, cost 0.0.
- Updated `docs/results.md` with before/after table, causes, run report folders, and evaluation-set limitations; updated README and architecture summaries.
