# 0003: Docker sandbox for Python execution

## Decision

Run `run_python` in a fresh Docker container per call with no network, read-only root filesystem, non-root uid 10001, read-only `/data`, writable `/output`, CPU/memory/pids limits, 30-second timeout, and cleanup.

## Why

Agent-written analysis code must not access the network, host secrets, or other workspaces' data. A fresh container avoids state leakage between runs.

## Consequences

The runner needs Docker CLI access from the process that executes it. In Docker Compose deployment, sandbox wiring must be completed before `run_python` can execute from inside the API container. Workspace files are staged under original filenames for `/data`; staging directories are removed after each run.
