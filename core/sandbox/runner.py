from __future__ import annotations

import mimetypes
import subprocess
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

MAX_STDOUT_CHARS = 2000
DEFAULT_SANDBOX_IMAGE = "vda-sandbox:local"


class SandboxArtifact(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    path: str
    size_bytes: int
    media_type: str


class RunPythonResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: UUID
    stdout: str
    stderr: str
    exit_code: int
    timed_out: bool
    artifacts: list[SandboxArtifact] = Field(default_factory=list)


def _as_text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


class SandboxRunner:
    def __init__(
        self,
        *,
        upload_dir: Path,
        artifact_root: Path,
        image: str = DEFAULT_SANDBOX_IMAGE,
        docker_binary: str = "docker",
        timeout_seconds: float = 30.0,
        memory_limit: str = "512m",
        cpu_limit: str = "1.0",
        pids_limit: int = 128,
    ) -> None:
        self._upload_dir = upload_dir
        self._artifact_root = artifact_root
        self._image = image
        self._docker_binary = docker_binary
        self._timeout_seconds = timeout_seconds
        self._memory_limit = memory_limit
        self._cpu_limit = cpu_limit
        self._pids_limit = pids_limit

    @staticmethod
    def _container_name(run_id: UUID) -> str:
        return f"vda-sandbox-{run_id.hex[:16]}"

    def _workspace_data_dir(self, workspace_id: UUID) -> Path:
        return (self._upload_dir / str(workspace_id)).resolve()

    def _artifact_dir(self, workspace_id: UUID, run_id: UUID) -> Path:
        return (self._artifact_root / str(workspace_id) / str(run_id)).resolve()

    def build_command(self, workspace_id: UUID, run_id: UUID) -> list[str]:
        data_dir = self._workspace_data_dir(workspace_id)
        artifact_dir = self._artifact_dir(workspace_id, run_id)
        return [
            self._docker_binary,
            "run",
            "--rm",
            "--interactive",
            "--name",
            self._container_name(run_id),
            "--network",
            "none",
            "--read-only",
            "--user",
            "10001:10001",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            str(self._pids_limit),
            "--cpus",
            str(self._cpu_limit),
            "--memory",
            self._memory_limit,
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--mount",
            f"type=bind,source={data_dir},target=/data,readonly",
            "--mount",
            f"type=bind,source={artifact_dir},target=/output",
            "--workdir",
            "/data",
            "--env",
            "MPLCONFIGDIR=/tmp/matplotlib",
            "--env",
            "HOME=/tmp",
            self._image,
            "python",
            "-",
        ]

    def run_python(self, workspace_id: UUID, code: str) -> RunPythonResult:
        run_id = uuid4()
        data_dir = self._workspace_data_dir(workspace_id)
        data_dir.mkdir(parents=True, exist_ok=True)
        artifact_dir = self._artifact_dir(workspace_id, run_id)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        artifact_dir.chmod(0o777)

        command = self.build_command(workspace_id, run_id)
        container_name = self._container_name(run_id)
        timed_out = False
        try:
            completed = subprocess.run(
                command,
                input=code,
                text=True,
                capture_output=True,
                timeout=self._timeout_seconds,
                check=False,
            )
            stdout = completed.stdout or ""
            stderr = completed.stderr or ""
            exit_code = completed.returncode
        except subprocess.TimeoutExpired as exc:
            self._remove_container(container_name)
            timed_out = True
            stdout = _as_text(exc.stdout)
            stderr = _as_text(exc.stderr)
            timeout_message = "Thời gian thực thi vượt quá giới hạn."
            stderr = f"{stderr}\n{timeout_message}".strip()
            exit_code = -1

        artifacts = self._collect_artifacts(workspace_id, run_id, artifact_dir)
        return RunPythonResult(
            run_id=run_id,
            stdout=stdout[:MAX_STDOUT_CHARS],
            stderr=stderr[:MAX_STDOUT_CHARS],
            exit_code=exit_code,
            timed_out=timed_out,
            artifacts=artifacts,
        )

    def _remove_container(self, container_name: str) -> None:
        subprocess.run(
            [self._docker_binary, "rm", "-f", container_name],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

    @staticmethod
    def _collect_artifacts(
        workspace_id: UUID,
        run_id: UUID,
        artifact_dir: Path,
    ) -> list[SandboxArtifact]:
        del workspace_id
        artifacts: list[SandboxArtifact] = []
        if not artifact_dir.exists():
            return artifacts
        root = artifact_dir.resolve()
        for path in sorted(artifact_dir.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            resolved = path.resolve()
            if root not in resolved.parents:
                continue
            relative = path.relative_to(artifact_dir).as_posix()
            media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            artifacts.append(
                SandboxArtifact(
                    name=relative,
                    path=f"{run_id}/{relative}",
                    size_bytes=path.stat().st_size,
                    media_type=media_type,
                )
            )
        return artifacts
