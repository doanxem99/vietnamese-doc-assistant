from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
from fastapi.testclient import TestClient
from helpers import signup_user

from apps.api.config import Settings
from apps.api.main import create_app

TEST_DATABASE_URL = "postgresql://app:app@localhost:5432/vietnamese_doc_assistant"
TEST_REDIS_URL = "redis://localhost:6379/0"


def _fresh_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "fresh-uploads",
        artifact_root=tmp_path / "fresh-artifacts",
    )
    return TestClient(create_app(settings))


def test_workspace_endpoints_require_login(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    del db_conn
    with _fresh_client(tmp_path) as client:
        workspace_id = uuid4()
        requests = (
            client.get("/workspaces"),
            client.post("/workspaces", json={"name": "No auth"}),
            client.get(f"/workspaces/{workspace_id}/files"),
            client.post(
                f"/workspaces/{workspace_id}/files",
                files={"file": ("contract.pdf", b"%PDF-1.4\n", "application/pdf")},
            ),
            client.post(f"/workspaces/{workspace_id}/questions", json={"question": "Hỏi"}),
            client.get(f"/workspaces/{workspace_id}/artifacts/{uuid4()}/chart.png"),
            client.post(
                f"/workspaces/{workspace_id}/runs/{uuid4()}/feedback",
                json={"rating": 1},
            ),
        )

    assert [response.status_code for response in requests] == [401] * len(requests)


def test_user_cannot_access_another_users_workspace_or_children(
    api_client: TestClient,
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    created = api_client.post("/workspaces", json={"name": "Workspace A"})
    assert created.status_code == 201
    workspace_id = created.json()["id"]
    uploaded = api_client.post(
        f"/workspaces/{workspace_id}/files",
        files={"file": ("contract.pdf", b"%PDF-1.4\n", "application/pdf")},
    )
    assert uploaded.status_code == 201
    file_id = uploaded.json()["id"]
    run_id = uuid4()
    db_conn.execute(
        "INSERT INTO run_logs (id, workspace_id, question) VALUES (%s, %s, %s)",
        (run_id, UUID(workspace_id), "Câu hỏi của A"),
    )
    db_conn.commit()

    logout = api_client.post("/auth/logout")
    assert logout.status_code == 204
    signup_user(api_client, email="user-b@example.com")

    listed = api_client.get("/workspaces")
    assert listed.status_code == 200
    assert all(item["id"] != workspace_id for item in listed.json())

    foreign_responses = (
        api_client.get(f"/workspaces/{workspace_id}/files"),
        api_client.get(f"/workspaces/{workspace_id}/files/{file_id}"),
        api_client.post(
            f"/workspaces/{workspace_id}/files",
            files={"file": ("hack.pdf", b"%PDF-1.4\n", "application/pdf")},
        ),
        api_client.post(f"/workspaces/{workspace_id}/files/{file_id}/clean"),
        api_client.post(f"/workspaces/{workspace_id}/files/{file_id}/retry"),
        api_client.post(
            f"/workspaces/{workspace_id}/runs/{run_id}/feedback",
            json={"rating": 1},
        ),
        api_client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": "Đọc tài liệu của A"},
        ),
        api_client.get(f"/workspaces/{workspace_id}/artifacts/{uuid4()}/chart.png"),
    )
    assert [response.status_code for response in foreign_responses] == [404] * len(
        foreign_responses
    )
