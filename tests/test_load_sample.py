from __future__ import annotations

import re
from pathlib import Path
from uuid import uuid4

import httpx2
import pytest

from evals.load_sample import (
    LoadResult,
    ensure_sample_data,
    ensure_sample_session,
    load_sample_workspace,
)


@pytest.fixture(scope="module")
def sample_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output_dir = tmp_path_factory.mktemp("loader_samples")
    ensure_sample_data(output_dir)
    return output_dir


class FakeSampleApi:
    def __init__(self) -> None:
        self.workspace_id = str(uuid4())
        self.workspace_exists = False
        self.files: dict[str, str] = {}
        self.upload_count = 0
        self.poll_count = 0

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if request.method == "GET" and path == "/workspaces":
            workspaces = (
                [
                    {
                        "id": self.workspace_id,
                        "name": "Sample workspace (synthetic)",
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ]
                if self.workspace_exists
                else []
            )
            return httpx2.Response(200, json=workspaces)
        if request.method == "POST" and path == "/workspaces":
            self.workspace_exists = True
            return httpx2.Response(
                201,
                json={
                    "id": self.workspace_id,
                    "name": "Sample workspace (synthetic)",
                    "created_at": "2026-01-01T00:00:00Z",
                },
            )
        upload_match = re.fullmatch(r"/workspaces/([^/]+)/files", path)
        if upload_match and request.method == "POST":
            self.upload_count += 1
            body = request.content.decode("utf-8", errors="ignore")
            name_match = re.search(r'filename="([^"]+)"', body)
            name = name_match.group(1) if name_match else f"file_{self.upload_count}.pdf"
            file_id = str(uuid4())
            self.files[name] = file_id
            return httpx2.Response(
                201,
                json={
                    "id": file_id,
                    "workspace_id": self.workspace_id,
                    "original_name": name,
                    "file_type": Path(name).suffix.lstrip("."),
                    "size_bytes": len(request.content),
                    "status": "queued",
                    "error_message": None,
                    "created_at": "2026-01-01T00:00:00Z",
                    "updated_at": "2026-01-01T00:00:00Z",
                },
            )
        files_match = re.fullmatch(r"/workspaces/([^/]+)/files", path)
        if files_match and request.method == "GET":
            self.poll_count += 1
            files = [
                {
                    "id": file_id,
                    "workspace_id": self.workspace_id,
                    "original_name": name,
                    "file_type": Path(name).suffix.lstrip("."),
                    "size_bytes": 100,
                    "status": "ready",
                    "error_message": None,
                    "created_at": "2026-01-01T00:00:00Z",
                    "updated_at": "2026-01-01T00:00:00Z",
                }
                for name, file_id in self.files.items()
            ]
            return httpx2.Response(200, json=files)
        return httpx2.Response(404, json={"detail": "not found"})

    def client(self) -> httpx2.Client:
        return httpx2.Client(transport=httpx2.MockTransport(self.handler))


def test_ensure_sample_data_generates_fourteen_files(sample_dir: Path) -> None:
    files = ensure_sample_data(sample_dir)
    assert len(files) == 14
    assert any(path.name == "price_list_2026.pdf" for path in files)
    assert any(path.name == "sales_2026.xlsx" for path in files)


def test_loader_creates_workspace_uploads_all_files_and_reuses_it(sample_dir: Path) -> None:
    api = FakeSampleApi()
    client = api.client()
    try:
        first = load_sample_workspace(
            client,
            sample_dir,
            poll_interval=0.0,
            timeout_seconds=5.0,
        )
        second = load_sample_workspace(
            client,
            sample_dir,
            poll_interval=0.0,
            timeout_seconds=5.0,
        )
    finally:
        client.close()

    assert isinstance(first, LoadResult)
    assert first.created_workspace is True
    assert first.uploaded_files == 14
    assert first.skipped_files == 0
    assert first.ready_files == 14
    assert first.failed_files == []
    assert second.created_workspace is False
    assert second.uploaded_files == 0
    assert second.skipped_files == 14
    assert second.workspace_id == first.workspace_id
    assert api.upload_count == 14


def test_loader_raises_on_failed_file_or_timeout(sample_dir: Path) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if request.method == "GET" and path == "/workspaces":
            return httpx2.Response(200, json=[])
        if request.method == "POST" and path == "/workspaces":
            return httpx2.Response(
                201,
                json={
                    "id": str(uuid4()),
                    "name": "Sample workspace (synthetic)",
                    "created_at": "2026-01-01T00:00:00Z",
                },
            )
        if request.method == "POST" and path.endswith("/files"):
            return httpx2.Response(500, json={"detail": "upload failed"})
        return httpx2.Response(404, json={"detail": "not found"})

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    try:
        with pytest.raises(RuntimeError, match="upload failed"):
            load_sample_workspace(client, sample_dir, poll_interval=0.0, timeout_seconds=1.0)
    finally:
        client.close()


def test_ensure_sample_session_signs_up_new_user() -> None:
    calls: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.path)
        if request.method == "POST" and request.url.path == "/auth/signup":
            return httpx2.Response(
                201,
                json={
                    "id": str(uuid4()),
                    "email": "sample@example.local",
                    "is_admin": False,
                    "created_at": "2026-01-01T00:00:00Z",
                },
            )
        return httpx2.Response(404, json={"detail": "not found"})

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    try:
        ensure_sample_session(
            client,
            email="sample@example.local",
            password="sample-password-2026",
        )
    finally:
        client.close()
    assert calls == ["/auth/signup"]


def test_ensure_sample_session_logs_in_existing_user() -> None:
    calls: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.path)
        if request.method == "POST" and request.url.path == "/auth/signup":
            return httpx2.Response(409, json={"detail": "Email này đã được đăng ký."})
        if request.method == "POST" and request.url.path == "/auth/login":
            return httpx2.Response(
                200,
                json={
                    "id": str(uuid4()),
                    "email": "sample@example.local",
                    "is_admin": False,
                    "created_at": "2026-01-01T00:00:00Z",
                },
            )
        return httpx2.Response(404, json={"detail": "not found"})

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    try:
        ensure_sample_session(
            client,
            email="sample@example.local",
            password="sample-password-2026",
        )
    finally:
        client.close()
    assert calls == ["/auth/signup", "/auth/login"]


def test_ensure_sample_session_rejects_invalid_credentials() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST" and request.url.path == "/auth/signup":
            return httpx2.Response(409, json={"detail": "Email này đã được đăng ký."})
        if request.method == "POST" and request.url.path == "/auth/login":
            return httpx2.Response(401, json={"detail": "Email hoặc mật khẩu không đúng."})
        return httpx2.Response(404, json={"detail": "not found"})

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    try:
        with pytest.raises(RuntimeError, match="login"):
            ensure_sample_session(
                client,
                email="sample@example.local",
                password="wrong-password",
            )
    finally:
        client.close()
