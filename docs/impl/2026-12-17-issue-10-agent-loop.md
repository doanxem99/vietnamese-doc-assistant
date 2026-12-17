# Issue 10: Agent loop, final_answer, verifier, and run logging

## Goal

Implement a hand-written tool-calling agent with limits, `run_python` retry handling, citation/number verification with one correction round, refusal handling, and persisted run traces.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #10.

## Files

| Path | Responsibility |
|---|---|
| `core/agent/tools.py` | Tool definitions, `ToolOutput`, toolkit protocol, and real `WorkspaceToolkit` |
| `core/agent/prompts.py` | Vietnamese system prompt and verifier retry prompt |
| `core/agent/verifier.py` | Citation, artifact, refusal, and number verification |
| `core/agent/loop.py` | Agent loop, limits, final_answer handling, retries, run result model |
| `core/agent/__init__.py` | Public exports |
| `core/repository.py` | Run log and agent trace persistence functions |
| `tests/test_agent_loop.py` | Fake model/toolkit tests for tool calls, limits, retries, verifier, refusal, and DB logs |
| `tests/test_verifier.py` | Pure verifier unit tests for citations, artifacts, numbers, refusal |

## Interfaces

- `Agent(llm, toolkit, conn, workspace_id, max_tool_calls=12, max_seconds=120.0, clock=time.monotonic).run(question) -> AgentRunResult`
- `AgentRunResult`: `run_id`, `answer`, `citations`, `artifacts`, `verifier_passed`, `verifier_errors`, `limit_reached`, `refusal`, `steps`, `total_tokens`, `cost_usd`, `total_seconds`, `model_calls`.
- `WorkspaceToolkit.execute(tool_name, arguments) -> ToolOutput`.
- `verify_answer(...) -> VerifierResult`.
- `create_run_log`, `append_agent_trace`, `finish_run_log` in `core/repository.py`.

## Rules

- Hand-written loop; no agent framework; model temperature is 0.
- At most 12 tool calls (including `final_answer`) and 120 seconds per question.
- On a limit, return a Vietnamese answer that states what is verified and what is missing, with `limit_reached=True`.
- Failed `run_python` calls may be retried with corrected code up to 3 times (4 total attempts); further calls return an error tool result.
- Every citation id must exist in this run's `search_documents` results; every artifact id must be a `run_python` run id from this run.
- Every number in the answer must appear in a cited chunk's text or in a `run_python` output from this run.
- Verifier failure sends the answer back to the model once; second failure is returned with `verifier_passed=False`.
- Exact refusal answer with no citations/artifacts passes verification.
- Persist run log and agent traces for every run.

## Tasks

1. [x] Write failing verifier unit tests and agent loop tests with scripted model and fake toolkit.
2. [x] Implement verifier, toolkit definitions, repository logging, prompts, and agent loop until tests pass.
3. [x] Run full verification, review, and record results.

## Verification results

- `.venv/bin/python -m pytest -q`: 99 passed, 1 skipped (live LLM opt-in) with Docker, PostgreSQL/pgvector, and Redis.
- `.venv/bin/python -m ruff check .`, `ruff format --check .`, and `mypy apps core evals tests` pass.
- Tests cover tool calls, final_answer, citation/number verification, one verifier correction round, refusal, 12-tool-call limit, time limit, run_python retry limit, artifact verification, and persisted run log/traces.
- Citation markers such as `[1]` are ignored when extracting answer numbers; Vietnamese dotted numbers and formatted outputs are normalized for comparison.

## Accepted risks and shortcuts

- Citation claim-level checking is conservative: it verifies citation ids and requires at least one citation or code artifact, not NLP claim segmentation.
- `final_answer` counts as one tool call; `run_python` retries are counted per call.
- Agent tool output serialization sends structured JSON to the model; further token trimming is part of phase 2.
