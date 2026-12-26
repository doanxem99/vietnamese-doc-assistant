from __future__ import annotations

import mimetypes
import os
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

MAX_STDOUT_CHARS = 4000
DEFAULT_SANDBOX_IMAGE = "vda-sandbox:local"
SANDBOX_UID = 10001
# Group-writable only: the container runs as uid 10001 with the host process gid.
ARTIFACT_DIR_MODE = 0o770


class SandboxUnavailableError(RuntimeError):
    """Raised when Docker or the sandbox image cannot run Python."""


SANDBOX_UNAVAILABLE_ANSWER = "Chức năng tính toán đang gặp sự cố"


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
    stdout_truncated: bool = False
    artifacts: list[SandboxArtifact] = Field(default_factory=list)


def _decode(value: bytes | None) -> str:
    if value is None:
        return ""
    return value.decode("utf-8", errors="replace")


def _truncate_output(text: str, limit: int = MAX_STDOUT_CHARS) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    cut = text[:limit]
    newline = cut.rfind("\n")
    if newline >= 0:
        cut = cut[: newline + 1]
    return cut, True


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

    def build_command(
        self,
        workspace_id: UUID,
        run_id: UUID,
        *,
        data_dir: Path | None = None,
    ) -> list[str]:
        source_dir = data_dir if data_dir is not None else self._workspace_data_dir(workspace_id)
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
            f"{SANDBOX_UID}:{os.getgid()}",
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
            "--memory-swap",
            self._memory_limit,
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--mount",
            f"type=bind,source={source_dir},target=/data,readonly",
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

    @staticmethod
    def _safe_data_target(name: str) -> Path | None:
        candidate = Path(name)
        if candidate.is_absolute():
            return None
        parts = candidate.parts
        if not parts or any(part in {"", ".", ".."} for part in parts):
            return None
        if len(parts) == 1:
            return Path(parts[0])
        if len(parts) == 2 and parts[0] in {"clean", "tables"}:
            return Path(parts[0]) / parts[1]
        return None

    def _prepare_named_data_dir(
        self,
        workspace_id: UUID,
        run_id: UUID,
        data_files: Mapping[str, str],
    ) -> Path:
        staging_dir = self._artifact_root / "_sandbox_data" / str(workspace_id) / str(run_id)
        staging_dir.mkdir(parents=True, exist_ok=True)
        staging_dir.chmod(0o755)
        upload_root = self._upload_dir.resolve()
        used_names: set[str] = set()
        for original_name, storage_path in data_files.items():
            source = (upload_root / storage_path).resolve()
            if upload_root not in source.parents or not source.is_file():
                continue
            target_relative = self._safe_data_target(original_name)
            if target_relative is None:
                continue
            used_key = target_relative.as_posix()
            if used_key in used_names:
                continue
            used_names.add(used_key)
            target = staging_dir / target_relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.parent != staging_dir:
                target.parent.chmod(0o755)
            shutil.copyfile(source, target)
            target.chmod(0o644)
        return staging_dir

    def run_python(
        self,
        workspace_id: UUID,
        code: str,
        *,
        data_files: Mapping[str, str] | None = None,
    ) -> RunPythonResult:
        run_id = uuid4()
        staging_dir: Path | None = None
        if data_files is not None:
            staging_dir = self._prepare_named_data_dir(workspace_id, run_id, data_files)
            data_dir = staging_dir
        else:
            data_dir = self._workspace_data_dir(workspace_id)
            data_dir.mkdir(parents=True, exist_ok=True)
        artifact_dir = self._artifact_dir(workspace_id, run_id)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        if artifact_dir.is_symlink():
            raise RuntimeError("Artifact directory must not be a symlink")
        artifact_dir.chmod(ARTIFACT_DIR_MODE)

        command = self.build_command(workspace_id, run_id, data_dir=data_dir)
        container_name = self._container_name(run_id)
        timed_out = False
        try:
            try:
                completed = subprocess.run(
                    command,
                    input=code.encode("utf-8"),
                    capture_output=True,
                    timeout=self._timeout_seconds,
                    check=False,
                )
                stdout, stdout_truncated = _truncate_output(_decode(completed.stdout))
                stderr = _decode(completed.stderr)
                if len(stderr) > MAX_STDOUT_CHARS:
                    stderr = stderr[-MAX_STDOUT_CHARS:]
                exit_code = completed.returncode
                if exit_code == 125:
                    raise SandboxUnavailableError(SANDBOX_UNAVAILABLE_ANSWER)
            except SandboxUnavailableError:
                raise
            except OSError as exc:
                raise SandboxUnavailableError(SANDBOX_UNAVAILABLE_ANSWER) from exc
            except subprocess.TimeoutExpired as exc:
                self._remove_container(container_name)
                timed_out = True
                stdout, stdout_truncated = _truncate_output(_decode(exc.stdout))
                timeout_message = "Thời gian thực thi vượt quá giới hạn."
                raw_stderr = _decode(exc.stderr)
                max_prefix = max(0, MAX_STDOUT_CHARS - len(timeout_message) - 1)
                stderr = (
                    f"{raw_stderr[-max_prefix:] if max_prefix else ''}\n{timeout_message}".strip()
                )
                if len(stderr) > MAX_STDOUT_CHARS:
                    stderr = stderr[-MAX_STDOUT_CHARS:]
                exit_code = -1

            artifacts = self._collect_artifacts(workspace_id, run_id, artifact_dir)
            return RunPythonResult(
                run_id=run_id,
                stdout=stdout,
                stderr=stderr,
                exit_code=exit_code,
                timed_out=timed_out,
                stdout_truncated=stdout_truncated,
                artifacts=artifacts,
            )
        finally:
            if staging_dir is not None:
                shutil.rmtree(staging_dir, ignore_errors=True)

    def _remove_container(self, container_name: str) -> None:
        subprocess.run(
            [self._docker_binary, "rm", "-f", container_name],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

    @staticmethod
    def _iter_regular_files(root: Path) -> list[Path]:
        # Container is stopped before collection; never follow symlinks from the output mount.
        files: list[Path] = []
        stack = [root]
        while stack:
            current = stack.pop()
            with os.scandir(current) as entries:
                for entry in entries:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(Path(entry.path))
                    elif entry.is_file(follow_symlinks=False):
                        files.append(Path(entry.path))
        return sorted(files)

    @classmethod
    def _collect_artifacts(
        cls,
        workspace_id: UUID,
        run_id: UUID,
        artifact_dir: Path,
    ) -> list[SandboxArtifact]:
        del workspace_id
        artifacts: list[SandboxArtifact] = []
        if not artifact_dir.exists():
            return artifacts
        for path in cls._iter_regular_files(artifact_dir):
            relative_path = path.relative_to(artifact_dir)
            if ".." in relative_path.parts:
                continue
            relative = relative_path.as_posix()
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
