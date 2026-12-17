# Issue 9: Code sandbox and run_python tool

## Goal

Run agent-written Python analysis code in an isolated Docker container with no network, non-root user, read-only workspace data, resource limits, 30-second timeout, artifact capture, and stdout truncation.

Plan path: `PROJECT_BRIEF.md` and GitHub issue #9.

## Files

| Path | Responsibility |
|---|---|
| `infra/Dockerfile.sandbox` | Python 3.12 sandbox image with pandas, numpy, matplotlib, and non-root user |
| `core/sandbox/runner.py` | Docker container lifecycle, command flags, timeout cleanup, stdout/error/artifact results |
| `core/sandbox/__init__.py` | Public exports |
| `tests/test_sandbox.py` | Docker integration tests for isolation, limits, timeout, cleanup, artifacts, truncation |
| `.github/workflows/ci.yml` | Build sandbox image before Python tests |

## Interface

- `SandboxRunner(image="vda-sandbox:local", upload_dir=..., artifact_root=..., timeout_seconds=30.0, ...)`
- `runner.run_python(workspace_id, code) -> RunPythonResult`
- `RunPythonResult`: `run_id`, `stdout`, `stderr`, `exit_code`, `timed_out`, `artifacts`.
- `SandboxArtifact`: `name`, `path`, `size_bytes`, `media_type`.

## Container rules

- `--network none`
- `--read-only` root filesystem
- `--user 10001:10001`, `--cap-drop ALL`, `--security-opt no-new-privileges`
- `--cpus`, `--memory`, `--pids-limit`
- workspace data mounted read-only at `/data`
- per-run output directory mounted writable at `/output`
- `/tmp` tmpfs for matplotlib config
- container removed after execution; timed-out container force-removed

## Tasks

1. [x] Build sandbox image and write failing Docker integration tests for non-root, read-only data, no network, timeout, cleanup, stdout truncation, artifacts, and environment isolation.
2. [x] Implement runner and tool until tests pass.
3. [x] Wire CI image build and run full verification.
4. [x] Review and record results.

## Verification results

- `.venv/bin/python -m pytest -q`: 85 passed, 1 skipped (live LLM opt-in) with Docker, PostgreSQL/pgvector, and Redis.
- `.venv/bin/python -m ruff check .`, `ruff format --check .`, and `mypy apps core evals tests` pass.
- Docker integration tests prove non-root uid 10001, read-only `/data`, blocked network, memory limit enforcement (swap disabled), timeout container removal, stdout truncation to 2,000 chars, matplotlib chart artifact capture, and host environment isolation.
- Artifact collection does not follow symlinks; artifact directory is group-writable `0o770` using host gid instead of `0o777`; timeout stderr always keeps the timeout message.
- CI Python job builds `vda-sandbox:local` before running tests.

## Accepted risks and shortcuts

- Sandbox runner shells out to the Docker CLI and requires Docker access from the process that runs it; production hardening can move this into a dedicated sandbox manager.
- CPU/memory flags are verified by command construction plus container behavior tests where practical.
- Artifacts are stored under `artifact_root/<workspace_id>/<run_id>/`; serving them to the frontend lands later.
