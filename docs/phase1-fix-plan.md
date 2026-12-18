# Phase 1 fix plan

This plan is for a coding agent. It explains why the phase 1 evaluation missed its targets and lists the fixes in order. Work through the tasks in order, one branch and one pull request per task, and finish each task's completion criterion before starting the next.

Analysis date: 2026-12-18, against `main` at `f5e3e5a`. The analysed evaluation run is the one recorded in `docs/results.md` (commit `745cb4e`, which was squash-merged and is not on `main`).

## Rules that apply to every task

`PROJECT_BRIEF.md` is the specification; read its "Working instructions for the coding AI" and "Engineering standards" sections before starting. The rules that matter most here:

- One task per branch and pull request, with tests in the same change. Commit messages use `feat:`, `fix:`, `docs:`, or `test:`.
- Tune prompts on the dev split only. Run the test split once, at the end (task 7).
- Ask the owner before running a real-model evaluation (`--provider opencode`): it spends tokens.
- Every result written to `docs/results.md` comes from an actual run, with its date and a commit that exists on `main`.
- A task is finished when the CI checks in `.github/workflows/ci.yml` pass locally: ruff check, ruff format check, mypy, pytest, and the fake-provider smoke eval.

## What failed

Phase 1 results on the held-back test split (15 questions × 3 runs):

| Question type | Runs | Correct | Hit 12-call limit |
|---|---:|---:|---:|
| Document lookup | 12 | 12 | 0 |
| Calculation | 12 | 1 | 11 |
| Mixed | 15 | 3 | 12 |
| Unanswerable | 6 | 6 | 0 |

Accuracy 48.9% (target 70%), citation correctness 42.9% (80%), stability 40% (60%), median latency 34.15 s (under 30 s). Refusal accuracy passed.

Nearly all of the failure is in calculation and mixed questions: 4 of 27 runs were correct. Document lookup and unanswerable questions already give 18 of 45 correct runs. To reach 70% accuracy (32 of 45), calculation and mixed need at least 14 of 27 runs correct. To reach 60% stability (9 of 15 questions correct in all 3 runs), at least 3 of the 9 calculation and mixed questions must be fully stable.

## Root causes

These causes come from reading the code and the question generator. The per-run traces (`evals/reports/phase1-test/report.json` and the `agent_traces` table) are not in the repository. If the database from the phase 1 run is available, read `agent_traces` to confirm causes 1 to 3 before task 1.

1. **The tool-call limit discards all work.** When the agent reaches 12 tool calls or 120 s, `core/agent/loop.py` returns the fixed `LIMIT_ANSWER` (defined at line 24, returned by `limit_result` at line 192) with no numbers and no citations. 23 of 27 calculation and mixed runs ended this way, so they were graded wrong even when `run_python` had already printed the right number. `PROJECT_BRIEF.md` requires the opposite: "On reaching a limit, answer with what is verified and say what is missing." `final_answer` also counts toward the 12 calls (line 275), and each verifier retry spends one more.
2. **The agent starts without workspace context, so it explores.** `SYSTEM_PROMPT` in `core/agent/prompts.py` lists rules but gives no file names, sheets, columns, workflow or call budget. A typical calculation run calls `list_files`, then `describe_table` several times, then `run_python` only to inspect the data, then the real calculation, then a re-check, and runs out of calls.
3. **The sandbox receives raw, messy spreadsheets.** `expenses_2026.csv` mixes three date formats (`dd/mm/yyyy`, `yyyy-mm-dd`, `dd-mm-yyyy`) and three amount formats (`1.200.000`; `1.200.000 đ`; `1200000`) on purpose (`evals/data/generate_spreadsheets.py` lines 95 to 111). `SandboxRunner._prepare_named_data_dir` (`core/sandbox/runner.py` line 128) copies the original file unchanged, so the brief's answer rule 4 ("normalised on load") never applies to calculations. The profiler (`core/ingestion/profiling.py`) never writes `detected_problems`, so `describe_table` (`core/retrieval/tools.py` line 238) always returns an empty list. The model discovers the mess by failing, which costs more calls. This affects q025, q043 and q047.
4. **Two expected answers for the mixed discount questions are wrong.** The contract applies the discount tier to monthly sales: "Mức chiết khấu áp dụng theo tổng doanh số thanh toán trong tháng" (`evals/data/generate_documents.py` line 204). The question generator applies the tier to the quarter total instead (`evals/data/generate_questions.py` lines 280 to 300). Recomputed values for the test split:

   | Question | Current expected answer (quarter tier) | Contract-correct answer (monthly tiers) |
   |---|---|---:|
   | q031 An Nhiên, Q1 | 72.549.180 | 57.566.130 |
   | q035 Bình Minh, Q1 | 78.921.000 | 55.244.700 |
   | q039 Hồng Phúc, Q1 | 66.138.080 | 66.138.080 |

   A model that follows the contract fails q031 and q035, so 6 of the 15 mixed test runs cannot be won. The dev-split discount questions have the same defect.
5. **Low citation correctness is mostly cause 1.** `evals/run.py` (lines 110 to 125) scores a run that has a source file but no citations as 0 of 1. The 12 mixed runs that hit the limit therefore add at least 12 failed citation slots. Citing several passages when one would do explains the rest.
6. **Latency and token cost follow from the call count.** Every model call resends the whole growing message history.

## Tasks

### Task 1: answer from verified results when a limit is reached

Files: `core/agent/loop.py`, `tests/test_agent_loop.py`.

Change the loop so that reaching the tool-call limit or the time limit triggers one final model call instead of returning `LIMIT_ANSWER` directly:

1. Stop counting `final_answer` toward `max_tool_calls`; count only the other tools.
2. When a limit is reached, append a user message such as "Đã hết lượt gọi công cụ. Hãy gọi final_answer ngay với các kết quả đã kiểm chứng và nói rõ phần còn thiếu." and call `self._llm.chat` with `tools` set to the `final_answer` definition only. `LLMClient.chat` has no `tool_choice` parameter, so offering a single tool is the way to steer it.
3. Run the response through the same path as a normal answer: a `final_answer` tool call or plain text goes through `self_check_answer`. If it passes, return it with `limit_reached=True`. If it fails, or the model calls another tool, return `LIMIT_ANSWER` as today.
4. Answer every pending tool call before adding the user message. When the loop stops in the middle of a batch of parallel tool calls (the limit check at line 273, or the `break` after a failed `final_answer` at line 330), the later calls in that assistant message have no tool reply, and OpenAI-compatible APIs reject a history like that. Add a `tool` message for each skipped call, for example "Bị bỏ qua: đã hết lượt gọi công cụ."

Completion criterion: the existing limit tests (`tests/test_agent_loop.py` around lines 298 and 330) are updated, and new tests cover (a) a fallback answer that passes the self-check and is returned with `limit_reached=True`, (b) a fallback answer that fails and returns `LIMIT_ANSWER`, (c) a limit hit in the middle of a parallel batch, where every `tool_call_id` in the history has a matching `tool` message, and (d) `final_answer` not counting toward the limit. Use the existing `ScriptedLLM` helper. All CI checks pass.

### Task 2: correct the discount questions

Files: `evals/data/generate_questions.py`, `evals/questions/questions.jsonl`, `docs/results.md`.

Compute the mixed discount answers the way the contract states: for each month of the quarter, find the tier for that customer's monthly revenue, compute the discount for the month, and sum the three months. Build a customer-by-month revenue total in `generate_questions()` next to `customer_quarter_revenue`, and update `reference_calculation` so it lists each month's revenue, tier and discount. Round each month's discount to whole đồng before summing, and keep `source_page=CONTRACT_PAGE_DISCOUNT`.

Regenerate the question file with `python -m evals.data.generate_questions`. Keep the question IDs and the `TEST_IDS` split unchanged. This corrects ground truth; it is not tuning on the test split. Record the change and the reason in `docs/results.md` under the phase 1 failure analysis, and note that the phase 1 numbers were measured against the old answers.

Completion criterion: q031 expects 57.566.130 đồng, q035 expects 55.244.700 đồng and q039 still expects 66.138.080 đồng. `test_generated_questions_are_deterministic_and_match_committed_file` passes against the regenerated file, and all CI checks pass.

### Task 3: give the agent a workspace summary up front

Files: `core/agent/loop.py`, `core/agent/prompts.py`, the two places that build an Agent (`apps/api/routes/workspaces.py` line 328 and `evals/run.py` line 301), tests.

Add an optional workspace summary to `Agent` and append it to the system prompt. Build it from data that already exists: `list_files` in `core/retrieval/tools.py` and each spreadsheet's stored profile. For each file include its name and type; for documents, the page count; for spreadsheets, each sheet's name, columns, types, row count, two sample rows, detected problems (from task 4 when that lands), and the path to use in `run_python` (`/data/<original name>`, or the clean copy from task 4). Keep the summary compact: one line per sheet plus the sample rows. Keep `list_files` and `describe_table` available as tools.

Completion criterion: a test shows the system message contains every file name and every sheet's columns for a fake workspace. Both `Agent` constructors pass the summary. All CI checks pass. On the dev split, calculation runs no longer start with `list_files` and `describe_table` calls.

### Task 4: clean spreadsheets at ingestion and flag problems

Files: `core/ingestion/profiling.py`, `core/ingestion/pipeline.py`, `core/sandbox/runner.py`, `core/agent/tools.py`, tests.

1. During profiling, detect columns whose text values parse with the existing `normalize_vietnamese_number` or `parse_vietnamese_date` (`core/ingestion/normalization.py`). Treat a column as a date when at least 95% of its non-empty values parse. Record each finding in the sheet profile as `detected_problems`, for example "Cột Ngày có 3 định dạng ngày: dd/mm/yyyy, yyyy-mm-dd, dd-mm-yyyy" or "Cột Số tiền là văn bản có dấu chấm phân cách hàng nghìn và hậu tố đ". `describe_table` already reads the `detected_problems` key.
2. Write a cleaned CSV per sheet next to the stored upload, with amounts as integers and dates as ISO `yyyy-mm-dd`, derived data.
3. Mount the clean copies in the sandbox at `/data/clean/<original stem>_<sheet>.csv` next to the originals. `WorkspaceToolkit.execute` for `run_python` builds the file mapping today; extend it to include the clean files.

Completion criterion: a test profiles the generated `expenses_2026.csv` and finds `detected_problems` for the date and amount columns. A test loads the clean copy with plain `pandas.read_csv` and gets an amount total equal to `sum(row[3] for row in generate_expense_rows())`; compute this in the test instead of hard-coding a test-split answer. A sandbox test reads a file from `/data/clean/`. All CI checks pass.

### Task 5: give the model a recipe and a visible budget

Files: `core/agent/prompts.py`, `core/agent/loop.py`, tests.

1. Add a short workflow to `SYSTEM_PROMPT`, written in Vietnamese and phrased as what to do:
   - Document question: `search_documents` once or twice, then `final_answer`.
   - Calculation: one `run_python` that loads the data (the clean copy when there is one), computes, and prints only the final numbers, then `final_answer`.
   - Mixed question: `search_documents` for the clause, one `run_python` for the calculation, then `final_answer`.
   - A run that succeeded is final; go straight to `final_answer` with its result.
2. Tell the model its budget: state the 12-call limit in the prompt, and append `"[Còn N/12 lượt gọi công cụ]"` to each tool result returned to the model. The verifier reads `run_python` numbers from `RunPythonResult.stdout` and `stderr`, not from the message content, so the appended line does not change verification.

Completion criterion: a loop test checks the budget line in tool messages. All CI checks pass. Tuning happens on the dev split only, and the owner approves each real-model run. Target: the median number of tool calls on dev calculation and mixed questions is 4 or fewer.

### Task 6: cite only the supporting passage

Files: `core/agent/prompts.py`, optionally `core/agent/self_check.py`, tests.

Tell the model to cite the one passage that contains each fact, usually a single chunk per fact. If dev-split runs still over-cite, add a self-check step that drops cited chunks sharing no number and no content word with the answer, before verification. Keep at least one citation whenever the answer states a document fact.

Completion criterion: citation correctness on the dev split is at least 80%, and any new self-check logic has unit tests. All CI checks pass.

### Task 7: re-evaluate and record

Files: `docs/results.md`, `README.md`.

1. With the owner's approval, run the dev split: `python -m evals.run --provider opencode --split dev --runs 3`. Fix regressions before going further.
2. With the owner's approval, run the test split once: `python -m evals.run --provider opencode --split test --runs 3`.
3. Add a new section to `docs/results.md` with before-and-after numbers, the date, and a commit hash that exists on `main`. The `--write-results-doc` flag overwrites the whole file and would erase the phase 1 failure analysis, so write the report elsewhere and copy the table into the new section.
4. Update the results table in `README.md`.

Completion criterion: `docs/results.md` keeps the phase 1 section and adds the new run, every number comes from that run's report, and each missed target is listed with its cause.
