# Issue 22: Phase 2 Acceptance Evaluation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete Phase 2 acceptance by running the held-back test evaluation with 3 runs per question, verifying Phase 2 targets, and updating acceptance docs and issue #22.

**Architecture:** Run `evals.run` on the host WSL Python with Docker Desktop providing the sandbox image and Compose providing PostgreSQL/Redis. The evaluation writes ignored report files under `evals/reports/phase2-test/`; results are recorded in tracked docs. No application code change is expected unless verification exposes a real defect.

**Tech Stack:** Python 3.12, pytest, FastAPI, PostgreSQL 16 + pgvector, Redis, Docker, OpenCode Go provider, Markdown docs.

**Spec:** GitHub issue #22 and `PROJECT_BRIEF.md`.

**Plan path:** this document, pending owner approval.

## Global Constraints

- Use actual runs only. Every reported number includes date, commit, and report source.
- Do not tune on the held-back `test` split. If a Phase 2 target misses, record it with cause and next step, leave issue #22 open, and stop for owner decision.
- The 5 scanned invoices (`q011`-`q015`) are in the `dev` split. Report the existing 3-run dev result at `79383cc` for invoice/OCR coverage; keep the held-back `test` split unchanged.
- Phase 2 target thresholds: accuracy >= 85%, citation correctness >= 90%, refusal accuracy >= 90%, stability >= 80%, cost <= 29,712.8 tokens/question (30% below Phase 1 baseline 42,446.9), median latency < 20s.
- The evaluation runner's built-in `EvalTargets` still use Phase 1 thresholds. Verify Phase 2 thresholds manually from `report.json` and state that clearly.
- Keep `shortcut` comments and existing comments unchanged.

## Review Focus

- The evaluation accidentally runs against the wrong database host (`db` instead of `localhost`) or writes uploads to an inaccessible path.
- A Docker/sandbox failure is counted as an answer error instead of fixing the environment first.
- Stability is claimed from fewer than 3 runs per question.
- Scanned invoice coverage is claimed from the test split when it comes from the dev split.
- Report numbers or commit/date are copied incorrectly into README or results docs.

---

### Task 1: Prepare environment and run Phase 2 acceptance evaluation

**Files:**
- Create (ignored): `evals/reports/phase2-test/report.json`
- Create (ignored): `evals/reports/phase2-test/report.md`

**Interfaces:**
- Command: `.venv/bin/python -m evals.run --provider opencode --split test --runs 3 --output-dir evals/reports/phase2-test`
- Host environment overrides:
  - `DATABASE_URL=postgresql://app:app@localhost:5432/vietnamese_doc_assistant`
  - `REDIS_URL=redis://localhost:6379/0`
  - `UPLOAD_DIR=$PWD/data/uploads`
  - `ARTIFACT_ROOT=$PWD/data/artifacts`
  - `SANDBOX_IMAGE=vda-sandbox:local`

- [x] **Step 1: Start Docker and required services**

Start Docker Desktop on Windows. Wait for the engine. Verify from WSL:

```bash
wsl -d Ubuntu-24.04 -- bash -lc 'docker version --format "{{.Server.Version}}"'
```

Expected: a Docker server version, no "docker command not found" or pipe error.

Start PostgreSQL and Redis from the repository root:

```bash
docker compose up -d db redis
```

Expected: both containers healthy; port 5432 and 6379 reachable from WSL.

- [x] **Step 2: Ensure sandbox image exists**

From WSL in the repository root:

```bash
docker image inspect vda-sandbox:local >/dev/null || docker build -f infra/Dockerfile.sandbox -t vda-sandbox:local .
```

Expected: `vda-sandbox:local` exists locally.

- [x] **Step 3: Smoke-check the evaluation runtime**

From WSL, with the environment overrides above, run a 1-question test split smoke check into a temporary directory. Expected: one result, no database or sandbox error. Delete only the temporary smoke output afterward.

- [x] **Step 4: Run the full held-back evaluation**

From WSL in the repository root with the environment overrides above:

```bash
.venv/bin/python -m evals.run --provider opencode --split test --runs 3 --output-dir evals/reports/phase2-test
```

Expected: `evals/reports/phase2-test/report.json` and `report.md` exist; `run_count == 45`, `question_count == 15`, `runs_per_question == 3`, and no result errors.

- [x] **Step 5: Verify Phase 2 targets**

Compute from `report.json` and compare to Phase 2 targets above. Confirm the commit recorded in the report is the current `main` commit (`910ca10` unless a later commit changed code/docs before the run). If all targets pass, continue. If any target misses, stop and report the miss; do not tune on the test split.

---

### Task 2: Record Phase 2 acceptance results

**Files:**
- Modify: `docs/results.md`

**Interfaces:**
- Adds one acceptance section after the probe section with date, commit, provider, split, questions, runs, metrics table, total tokens, breakdown, invoice coverage note, report location, and reproduction command.

- [x] **Step 1: Append the Phase 2 acceptance section**

Include exact values from `report.json`:
- Date, commit, provider, split, questions (15), runs per question (3).
- Table: Accuracy, Citation correctness, Refusal accuracy, Stability, Cost (tokens/question), Latency (median) with Phase 2 target and PASS/FAIL status.
- Total tokens and total cost.
- Per-type breakdown from the actual results.
- Note that scanned invoice questions `q011`-`q015` are in the dev split and passed in the 3-run dev run at `79383cc` (33/33 document lookup runs).
- State that the built-in report targets are Phase 1 thresholds and Phase 2 thresholds were verified from metrics.

- [x] **Step 2: Check consistency**

Run `git diff -- docs/results.md` and verify each number matches `report.json` exactly.

---

### Task 3: Update acceptance docs

**Files:**
- Modify: `README.md`
- Modify: `docs/architecture.md`
- Modify: `docs/results.md` known limitations section if the run exposes limitations.

**Interfaces:**
- README Results section reports the Phase 2 held-back acceptance result, keeping the Phase 1 baseline and dev-only note accurate.
- Architecture reflects implemented Phase 2 behavior and remaining limitations.

- [x] **Step 1: Update README Results**

Replace the Phase 2 dev-only paragraph with the Phase 2 held-back acceptance table/summary using actual numbers and commit/date. Keep Phase 1 summary for before/after context.

- [x] **Step 2: Update architecture stale Phase 2 notes**

Correct verified stale details, including:
- sandbox stdout truncation is `1,200` chars (not `2,000`);
- OCR is implemented for scanned PDF/image pages (`needs_ocr` is not a future Phase 2 placeholder);
- `search_documents` is capped at 2 calls per run and workspace summaries are cached;
- spreadsheet problem detection supports confirmed cleaning (original upload is preserved).

Read the relevant code before editing so each description matches current behavior.

- [x] **Step 3: Document known limitations**

Record only limitations observed from actual evaluation results or current documented constraints. Do not invent limitations.

---

### Task 4: Verify, commit, and open PR

**Files:**
- Modify: `docs/results.md`, `README.md`, `docs/architecture.md`
- Create: `docs/impl/2026-12-22-issue-22-phase2-acceptance.md` (if implementation notes are needed; keep this plan and append verification notes).

- [x] **Step 1: Run local verification**

From WSL in the repository root (database/redis/sandbox running):

```bash
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m mypy apps core evals tests
.venv/bin/python -m pytest -q
.venv/bin/python -m evals.run --provider fake --limit 10 --runs 1 --output-dir /tmp/eval-smoke
docker compose config --quiet
```

Expected: all pass; pytest reports the existing full suite passing (previous recorded baseline 152 passed, 1 skipped).

- [x] **Step 2: Review diff and commit**

Confirm only intended docs changed. Commit with a docs message referencing issue #22.

- [x] **Step 3: Push branch and open PR**

Push and open a PR with the measured results summary. Wait for CI green. If CI fails for a real reason, fix and re-run; do not merge red CI.

- [x] **Step 4: Update issue #22**

After PR/CI passes and acceptance report is complete, comment the final numbers and report path on issue #22, then close it.

## Implementation Notes and Verification

- Task 1 (2026-12-22): Started Docker Desktop and Compose `db`/`redis`; confirmed WSL Docker access and `vda-sandbox:local` image. Ran full held-back test split on `main` commit `910ca10`: 15 questions x 3 runs = 45 results, 0 errors, 704,154 total tokens, 15,647.9 tokens/question, 9.69s median latency, 100.0% accuracy, 100.0% citation correctness, 100.0% refusal accuracy, 100.0% stability. All Phase 2 targets passed. Report written to ignored `evals/reports/phase2-test/`.
- Task 2: Appended the acceptance section and Phase 2 targeted values to `docs/results.md`, plus the Phase 2 known limitations section.
- Task 3: Updated `README.md` Results to the held-back Phase 2 acceptance table and dev-split invoice coverage note. Updated `docs/architecture.md` for OCR fallback, confirmed spreadsheet cleaning, 1,000-char passage truncation, 1,200-char stdout truncation, 2-search cap, 64-entry workspace summary cache, and spreadsheet problem detection.
- Verification (WSL, 2026-12-22): `ruff check .` pass; `ruff format --check .` 110 files formatted; `mypy apps core evals tests` no issues in 74 source files; `pytest -q` 152 passed, 1 skipped; fake-provider 10-question smoke evaluation 100.0% accuracy; `docker compose config --quiet` pass. Web checks were not run locally because WSL has no Linux Node; no files under `apps/web` changed and CI web job passed.
- Review and delivery (2026-12-22): Cross-model review (`opencode-go/qwen3.7-plus`) found no P0-P3 findings. Opened PR #76 (`issue-22-phase2-acceptance`); GitHub CI checks `python`, `web`, and `compose` passed. Issue #22 updated with final numbers and closed.

## Accepted Risks and Shortcuts

- `shortcut: evals/metrics.py built-in targets remain phase 1 thresholds; Phase 2 targets were checked manually from report.json; update target constants if phase 2 thresholds become permanent CI criteria.`
- `shortcut: OCR coverage for the 5 scanned invoices comes from the 3-run dev evaluation at 79383cc because those questions are in the dev split; test split remains held back.`
- `shortcut: report files are git-ignored local artifacts; docs/results.md records exact command, date, commit, and numbers for reproduction.`

## Completion Criteria

- 45 held-back test runs completed (15 questions x 3 runs) with no runtime errors.
- All Phase 2 targets checked and reported with actual numbers, date, commit.
- Scanned invoice OCR coverage reported from dev 3-run result.
- `docs/results.md`, `README.md`, `docs/architecture.md`, and known limitations updated.
- Local checks pass and CI is green.
- Issue #22 updated and closed after acceptance is complete.
