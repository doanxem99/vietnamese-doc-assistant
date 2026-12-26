from __future__ import annotations

import contextlib
import mimetypes
import os
import shutil
import subprocess
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

MAX_STDOUT_CHARS = 4000
MAX_SANDBOX_OUTPUT_BYTES = 1024 * 1024
SANDBOX_FSIZE_LIMIT = "1048576:1048576"
DEFAULT_SANDBOX_IMAGE = "vda-sandbox:local"
SANDBOX_UID = 10001
# Group-writable only: the container runs as uid 10001 with the host process gid.
ARTIFACT_DIR_MODE = 0o770


class SandboxUnavailableError(RuntimeError):
    """Raised when Docker or the sandbox image cannot run Python."""


SANDBOX_UNAVAILABLE_ANSWER = "Chức năng tính toán đang gặp sự cố"


def clear_sandbox_staging(artifact_root: Path) -> None:
    root = artifact_root.resolve()
    target = (root / "_sandbox_data").resolve()
    if target == root or root not in target.parents:
        raise ValueError("Invalid sandbox staging path")
    if target.is_symlink() or target.is_file():
        target.unlink()
    elif target.exists():
        shutil.rmtree(target)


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
            "--log-driver",
            "none",
            "--ulimit",
            f"fsize={SANDBOX_FSIZE_LIMIT}",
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
                process = subprocess.Popen(
                    command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
            except OSError as exc:
                raise SandboxUnavailableError(SANDBOX_UNAVAILABLE_ANSWER) from exc

            stdout_buffer = bytearray()
            stderr_buffer = bytearray()
            buffer_lock = threading.Lock()
            limit_hit = threading.Event()
            total_bytes = [0]

            def read_stream(stream: Any, target: bytearray) -> None:
                exceeded = False
                try:
                    while True:
                        chunk = stream.read(65536 if exceeded else 4096)
                        if not chunk:
                            return
                        if exceeded:
                            continue
                        with buffer_lock:
                            remaining = MAX_SANDBOX_OUTPUT_BYTES - total_bytes[0]
                            if remaining > 0:
                                piece = chunk[:remaining]
                                target.extend(piece)
                                total_bytes[0] += len(piece)
                            if len(chunk) > max(0, remaining):
                                limit_hit.set()
                                exceeded = True
                except (OSError, ValueError):
                    return

            def write_stdin() -> None:
                if process.stdin is None:
                    return
                try:
                    process.stdin.write(code.encode("utf-8"))
                    process.stdin.flush()
                except (BrokenPipeError, OSError):
                    pass
                finally:
                    with contextlib.suppress(OSError):
                        process.stdin.close()

            stdout_thread = threading.Thread(
                target=read_stream,
                args=(process.stdout, stdout_buffer),
                daemon=True,
            )
            stderr_thread = threading.Thread(
                target=read_stream,
                args=(process.stderr, stderr_buffer),
                daemon=True,
            )
            stdin_thread = threading.Thread(target=write_stdin, daemon=True)
            stdout_thread.start()
            stderr_thread.start()
            stdin_thread.start()

            limit_stopped = False
            deadline = time.monotonic() + self._timeout_seconds
            while True:
                if limit_hit.is_set():
                    limit_stopped = True
                    self._remove_container(container_name)
                    if process.poll() is None:
                        process.kill()
                    break
                remaining_time = deadline - time.monotonic()
                if remaining_time <= 0:
                    timed_out = True
                    self._remove_container(container_name)
                    if process.poll() is None:
                        process.kill()
                    break
                try:
                    process.wait(timeout=min(0.05, remaining_time))
                    break
                except subprocess.TimeoutExpired:
                    continue

            if (timed_out or limit_stopped) and process.poll() is None:
                process.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=5)
            for thread in (stdout_thread, stderr_thread, stdin_thread):
                thread.join(timeout=1)
                if thread.is_alive():
                    for stream in (process.stdout, process.stderr):
                        if stream is not None:
                            with contextlib.suppress(OSError):
                                stream.close()
                    thread.join(timeout=1)

            raw_stdout = bytes(stdout_buffer)
            raw_stderr = bytes(stderr_buffer)
            if timed_out:
                stdout, stdout_truncated = _truncate_output(_decode(raw_stdout))
                timeout_message = "Thời gian thực thi vượt quá giới hạn."
                raw_error = _decode(raw_stderr)
                max_prefix = max(0, MAX_STDOUT_CHARS - len(timeout_message) - 1)
                stderr = (
                    f"{raw_error[-max_prefix:] if max_prefix else ''}\n{timeout_message}".strip()
                )
                if len(stderr) > MAX_STDOUT_CHARS:
                    stderr = stderr[-MAX_STDOUT_CHARS:]
                exit_code = -1
            else:
                stdout, stdout_truncated = _truncate_output(_decode(raw_stdout))
                if limit_stopped:
                    stdout_truncated = True
                stderr = _decode(raw_stderr)
                if len(stderr) > MAX_STDOUT_CHARS:
                    stderr = stderr[-MAX_STDOUT_CHARS:]
                exit_code = process.returncode if process.returncode is not None else -1
                if exit_code == 125:
                    raise SandboxUnavailableError(SANDBOX_UNAVAILABLE_ANSWER)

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
        try:
            subprocess.run(
                [self._docker_binary, "rm", "-f", container_name],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except subprocess.TimeoutExpired:
            try:
                subprocess.run(
                    [self._docker_binary, "kill", container_name],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                return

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
