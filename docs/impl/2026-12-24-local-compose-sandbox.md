# Local Compose Sandbox Wiring Fix

**Goal:** Make `docker compose up` run `run_python` questions locally by wiring the API container to Docker and host-visible `DATA_DIR` like production, instead of relying on a manual override.

**Plan:** `docs/impl/2026-12-24-issue-28-local-acceptance.md` (task 2 found the dev-compose sandbox gap during local acceptance; owner approved local-only completion with bug fixes on failing tests first).

## Files

- `docker-compose.yml`: API mounts `${DATA_DIR:-/srv/vda/data}` at the same host path, mounts `/var/run/docker.sock`, sets `UPLOAD_DIR`, `ARTIFACT_ROOT`, `SANDBOX_IMAGE`; worker uses the same bind and `UPLOAD_DIR`; remove the `uploads` named volume.
- `infra/Dockerfile.api`: install `docker-cli` for the API container.
- `.env.example`, `README.md`, `docs/architecture.md`: document `DATA_DIR`, data directory creation, and local sandbox wiring.
- `tests/test_production_compose.py`: regression test for dev compose sandbox wiring.

## Test

- `tests/test_production_compose.py::test_dev_compose_wires_docker_sandbox_and_shared_data_dir` failed first on missing `docker-cli`, then passed after the config change.

## Verification

- `pytest -q tests/test_production_compose.py` passed (3 tests).
- `ruff check` and `ruff format --check` passed on the test file.
- `docker compose --env-file .env.example config --quiet` and production compose config pass.
- Full suite run against temporary PostgreSQL/Redis containers: see final notes.

## Accepted Risks and Shortcuts

- `shortcut: DATA_DIR defaults to /srv/vda/data; local users must create it or set DATA_DIR to a writable absolute host path. Upgrade if named-volume sandbox mounts are implemented.`
- Dev compose still builds the sandbox image separately (`vda-sandbox:local`) rather than as a Compose service.
