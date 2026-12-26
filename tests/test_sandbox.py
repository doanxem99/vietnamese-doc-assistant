from __future__ import annotations

import io
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from core.sandbox.runner import (
    MAX_SANDBOX_OUTPUT_BYTES,
    MAX_STDOUT_CHARS,
    SANDBOX_FSIZE_LIMIT,
    SANDBOX_UNAVAILABLE_ANSWER,
    SandboxRunner,
    SandboxUnavailableError,
)

SANDBOX_IMAGE = os.environ.get("SANDBOX_IMAGE", "vda-sandbox:local")


@dataclass(frozen=True)
class SandboxEnv:
    runner: SandboxRunner
    workspace_id: UUID
    upload_dir: Path
    artifact_root: Path


@pytest.fixture
def sandbox_env(tmp_path: Path) -> SandboxEnv:
    workspace_id = uuid4()
    upload_dir = tmp_path / "uploads"
    workspace_dir = upload_dir / str(workspace_id)
    workspace_dir.mkdir(parents=True)
    input_file = workspace_dir / "input.txt"
    input_file.write_text("hello sandbox", encoding="utf-8")
    workspace_dir.chmod(0o755)
    input_file.chmod(0o644)
    artifact_root = tmp_path / "artifacts"
    runner = SandboxRunner(
        upload_dir=upload_dir,
        artifact_root=artifact_root,
        image=SANDBOX_IMAGE,
    )
    return SandboxEnv(
        runner=runner,
        workspace_id=workspace_id,
        upload_dir=upload_dir,
        artifact_root=artifact_root,
    )


def _sandbox_containers() -> list[str]:
    result = subprocess.run(
        ["docker", "ps", "-a", "--filter", "name=vda-sandbox-", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line.strip()]


def test_build_command_enforces_isolation_and_resource_limits(sandbox_env: SandboxEnv) -> None:
    command = sandbox_env.runner.build_command(sandbox_env.workspace_id, uuid4())

    assert "--rm" in command
    assert command[command.index("--network") + 1] == "none"
    assert "--read-only" in command
    assert command[command.index("--user") + 1] == f"10001:{os.getgid()}"
    assert command[command.index("--cap-drop") + 1] == "ALL"
    assert command[command.index("--security-opt") + 1] == "no-new-privileges"
    assert command[command.index("--pids-limit") + 1] == "128"
    assert command[command.index("--cpus") + 1] == "1.0"
    assert command[command.index("--memory") + 1] == "512m"
    assert command[command.index("--memory-swap") + 1] == "512m"
    assert command[command.index("--log-driver") + 1] == "none"
    assert command[command.index("--ulimit") + 1] == f"fsize={SANDBOX_FSIZE_LIMIT}"
    assert any("target=/data,readonly" in part for part in command)
    assert any("target=/output" in part and "readonly" not in part for part in command)
    assert command[-3:] == [SANDBOX_IMAGE, "python", "-"]


def test_run_python_reports_missing_docker_or_image_as_unavailable(
    sandbox_env: SandboxEnv,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Exited125:
        def __init__(self) -> None:
            self.returncode = 125
            self.stdin = io.BytesIO()
            self.stdout = io.BytesIO(b"")
            self.stderr = io.BytesIO(b"Cannot connect to the Docker daemon")

        def wait(self, timeout: float | None = None) -> int:
            del timeout
            return self.returncode

        def poll(self) -> int:
            return self.returncode

        def kill(self) -> None:
            pass

    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: Exited125())
    with pytest.raises(SandboxUnavailableError, match=SANDBOX_UNAVAILABLE_ANSWER):
        sandbox_env.runner.run_python(sandbox_env.workspace_id, "print(1)")

    def missing_docker(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise FileNotFoundError("docker")

    monkeypatch.setattr(subprocess, "Popen", missing_docker)
    with pytest.raises(SandboxUnavailableError, match=SANDBOX_UNAVAILABLE_ANSWER):
        sandbox_env.runner.run_python(sandbox_env.workspace_id, "print(1)")


def test_run_python_is_non_root_read_only_and_network_isolated(sandbox_env: SandboxEnv) -> None:
    code = """
import os
import socket

print("uid", os.getuid())
print("data", open("/data/input.txt", encoding="utf-8").read())
try:
    open("/data/new.txt", "w", encoding="utf-8").write("x")
    print("WRITE_OK")
except OSError:
    print("READ_ONLY")
try:
    socket.create_connection(("1.1.1.1", 80), timeout=1)
    print("NETWORK_OK")
except OSError:
    print("NETWORK_BLOCKED")
"""

    result = sandbox_env.runner.run_python(sandbox_env.workspace_id, code)

    assert result.exit_code == 0
    assert result.timed_out is False
    assert "uid 10001" in result.stdout
    assert "data hello sandbox" in result.stdout
    assert "READ_ONLY" in result.stdout
    assert "WRITE_OK" not in result.stdout
    assert "NETWORK_BLOCKED" in result.stdout
    assert "NETWORK_OK" not in result.stdout


def test_run_python_mounts_named_workspace_files(sandbox_env: SandboxEnv) -> None:
    source = sandbox_env.upload_dir / str(sandbox_env.workspace_id) / "abc123.xlsx"
    source.write_text("named data", encoding="utf-8")
    source.chmod(0o644)

    result = sandbox_env.runner.run_python(
        sandbox_env.workspace_id,
        'print(open("/data/sales_2026.xlsx", encoding="utf-8").read())',
        data_files={"sales_2026.xlsx": f"{sandbox_env.workspace_id}/abc123.xlsx"},
    )

    assert result.exit_code == 0
    assert "named data" in result.stdout
    staging = sandbox_env.artifact_root / "_sandbox_data" / str(sandbox_env.workspace_id)
    assert not any(staging.rglob("*")) if staging.exists() else True


def test_run_python_mounts_named_clean_files(sandbox_env: SandboxEnv) -> None:
    source = sandbox_env.upload_dir / str(sandbox_env.workspace_id) / "clean_source.csv"
    source.write_text("Ngày,Số tiền\n2026-01-01,1000\n", encoding="utf-8")
    source.chmod(0o644)

    result = sandbox_env.runner.run_python(
        sandbox_env.workspace_id,
        'print(open("/data/clean/expenses_2026_CSV.csv", encoding="utf-8").read())',
        data_files={"clean/expenses_2026_CSV.csv": f"{sandbox_env.workspace_id}/clean_source.csv"},
    )

    assert result.exit_code == 0
    assert "2026-01-01,1000" in result.stdout


def test_run_python_mounts_named_table_files(sandbox_env: SandboxEnv) -> None:
    source = sandbox_env.upload_dir / str(sandbox_env.workspace_id) / "table_source.csv"
    source.write_text("Ngày,Số tiền\n01/07/2026,1000\n", encoding="utf-8")
    source.chmod(0o644)

    result = sandbox_env.runner.run_python(
        sandbox_env.workspace_id,
        'print(open("/data/tables/chi_phi_CSV.csv", encoding="utf-8").read())',
        data_files={
            "tables/chi_phi_CSV.csv": f"{sandbox_env.workspace_id}/table_source.csv",
        },
    )

    assert result.exit_code == 0
    assert "01/07/2026,1000" in result.stdout


def test_run_python_can_read_xlsx_with_pandas(sandbox_env: SandboxEnv) -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(["Ngày đặt", "Đơn giá"])
    sheet.append(["2026-01-01", 1000])
    source = sandbox_env.upload_dir / str(sandbox_env.workspace_id) / "abc123.xlsx"
    workbook.save(str(source))
    source.chmod(0o644)

    result = sandbox_env.runner.run_python(
        sandbox_env.workspace_id,
        "import pandas as pd\ndf = pd.read_excel('/data/sales_2026.xlsx')\nprint(len(df))",
        data_files={"sales_2026.xlsx": f"{sandbox_env.workspace_id}/abc123.xlsx"},
    )

    assert result.exit_code == 0
    assert "1" in result.stdout


def test_run_python_keeps_stderr_tail_without_truncation_flag(sandbox_env: SandboxEnv) -> None:
    code = """
import sys
sys.stderr.write("x" * 5000 + "FINAL_ERROR")
raise SystemExit(1)
"""

    result = sandbox_env.runner.run_python(sandbox_env.workspace_id, code)

    assert result.exit_code != 0
    assert result.stdout_truncated is False
    assert len(result.stderr) <= MAX_STDOUT_CHARS
    assert result.stderr.endswith("FINAL_ERROR")


def test_run_python_returns_structured_error_on_exception(sandbox_env: SandboxEnv) -> None:
    code = 'print("before")\nraise ValueError("boom")\n'

    result = sandbox_env.runner.run_python(sandbox_env.workspace_id, code)

    assert result.exit_code != 0
    assert result.timed_out is False
    assert "before" in result.stdout
    assert "ValueError: boom" in result.stderr


def test_run_python_truncates_stdout_and_captures_chart_artifact(
    sandbox_env: SandboxEnv,
) -> None:
    code = """
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

print("x" * 4500)
print("last line should not appear")
fig, ax = plt.subplots()
ax.plot([1, 2, 3], [1, 4, 9])
fig.savefig("/output/chart.png")
"""

    result = sandbox_env.runner.run_python(sandbox_env.workspace_id, code)

    assert result.exit_code == 0
    assert result.stdout_truncated is True
    assert len(result.stdout) <= MAX_STDOUT_CHARS
    assert MAX_STDOUT_CHARS == 4000
    assert "last line should not appear" not in result.stdout
    assert len(result.artifacts) == 1
    artifact = result.artifacts[0]
    assert artifact.name == "chart.png"
    assert artifact.media_type == "image/png"
    assert artifact.size_bytes > 0
    assert artifact.path == f"{result.run_id}/chart.png"
    saved_path = sandbox_env.artifact_root / str(sandbox_env.workspace_id) / artifact.path
    assert saved_path.is_file()
    assert saved_path.read_bytes().startswith(b"\x89PNG")


def test_run_python_stops_container_after_output_limit(sandbox_env: SandboxEnv) -> None:
    runner = SandboxRunner(
        upload_dir=sandbox_env.upload_dir,
        artifact_root=sandbox_env.artifact_root,
        image=SANDBOX_IMAGE,
        timeout_seconds=15.0,
    )
    code = """
import sys
import time
chunk = "x" * 8192
for _ in range(300):
    sys.stdout.write(chunk)
    sys.stdout.flush()
time.sleep(10)
"""
    started = time.monotonic()
    result = runner.run_python(sandbox_env.workspace_id, code)
    elapsed = time.monotonic() - started

    assert result.timed_out is False
    assert result.stdout_truncated is True
    assert len(result.stdout) <= MAX_STDOUT_CHARS
    assert MAX_SANDBOX_OUTPUT_BYTES == 1024 * 1024
    assert elapsed < 10.0
    assert _sandbox_containers() == []


def test_run_python_timeout_kills_and_removes_container(sandbox_env: SandboxEnv) -> None:
    runner = SandboxRunner(
        upload_dir=sandbox_env.upload_dir,
        artifact_root=sandbox_env.artifact_root,
        image=SANDBOX_IMAGE,
        timeout_seconds=1.0,
    )

    result = runner.run_python(sandbox_env.workspace_id, "import time\ntime.sleep(10)\n")

    assert result.timed_out is True
    assert result.exit_code != 0
    assert _sandbox_containers() == []


def test_run_python_enforces_memory_limit(sandbox_env: SandboxEnv) -> None:
    code = """
try:
    data = bytearray(700 * 1024 * 1024)
    print("ALLOCATED", len(data))
except MemoryError:
    print("MEMORY_ERROR")
"""

    result = sandbox_env.runner.run_python(sandbox_env.workspace_id, code)

    assert "ALLOCATED" not in result.stdout
    assert result.exit_code != 0 or "MEMORY_ERROR" in result.stdout
    assert _sandbox_containers() == []


def test_run_python_does_not_expose_host_environment(
    sandbox_env: SandboxEnv,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SANDBOX_SECRET_SENTINEL", "secret-value")
    code = """
import os
print("SECRET" if "SANDBOX_SECRET_SENTINEL" in os.environ else "NO_SECRET")
"""

    result = sandbox_env.runner.run_python(sandbox_env.workspace_id, code)

    assert result.exit_code == 0
    assert "NO_SECRET" in result.stdout
    assert "secret-value" not in result.stdout
    assert _sandbox_containers() == []
