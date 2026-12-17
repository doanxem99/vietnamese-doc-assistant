from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import psycopg
import redis
from fastapi.testclient import TestClient

from apps.api.config import Settings
from apps.api.main import create_app
from core.queue import INGESTION_QUEUE_KEY
from core.repository import set_file_status

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://app:app@localhost:5432/vietnamese_doc_assistant",
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/0")


def create_workspace(client: TestClient, name: str = "Không gian làm việc") -> str:
    response = client.post("/workspaces", json={"name": name})
    assert response.status_code == 201
    return str(response.json()["id"])


def upload_pdf(
    client: TestClient, workspace_id: str, content: bytes = b"%PDF-1.4\n% synthetic\n"
) -> dict[str, Any]:
    response = client.post(
        f"/workspaces/{workspace_id}/files",
        files={"file": ("contract.pdf", content, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


def test_create_workspace_and_list_empty_files(api_client: TestClient) -> None:
    workspace_id = create_workspace(api_client, "Cửa hàng Minh An")

    response = api_client.get(f"/workspaces/{workspace_id}/files")

    assert response.status_code == 200
    assert response.json() == []


def test_upload_valid_pdf_stores_file_creates_record_and_enqueues_job(
    api_client: TestClient,
    upload_dir: Path,
    redis_client: redis.Redis,
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id = create_workspace(api_client)
    content = b"%PDF-1.4\n% synthetic test\n"

    data = upload_pdf(api_client, workspace_id, content)

    assert data["workspace_id"] == workspace_id
    assert data["original_name"] == "contract.pdf"
    assert data["file_type"] == "pdf"
    assert data["size_bytes"] == len(content)
    assert data["status"] == "queued"
    assert data["error_message"] is None
    assert "storage_path" not in data

    stored_files = list(upload_dir.rglob("*.pdf"))
    assert len(stored_files) == 1
    assert stored_files[0].read_bytes() == content
    relative_path = stored_files[0].relative_to(upload_dir)
    assert workspace_id in relative_path.parts
    assert "contract.pdf" not in relative_path.parts

    row = db_conn.execute(
        "SELECT workspace_id, original_name, status FROM files WHERE id = %s",
        (data["id"],),
    ).fetchone()
    assert row is not None
    assert str(row["workspace_id"]) == workspace_id
    assert row["status"] == "queued"

    queued = redis_client.lrange(INGESTION_QUEUE_KEY, 0, -1)
    assert len(queued) == 1
    job = json.loads(queued[0])
    assert job == {"file_id": data["id"], "workspace_id": workspace_id}


def test_upload_rejects_invalid_type_signature_empty_and_oversize(
    api_client: TestClient,
    upload_dir: Path,
    redis_client: redis.Redis,
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    del db_conn
    workspace_id = create_workspace(api_client)

    unsupported = api_client.post(
        f"/workspaces/{workspace_id}/files",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    bad_signature = api_client.post(
        f"/workspaces/{workspace_id}/files",
        files={"file": ("contract.pdf", b"not a pdf", "application/pdf")},
    )
    empty = api_client.post(
        f"/workspaces/{workspace_id}/files",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    csv_with_nul = api_client.post(
        f"/workspaces/{workspace_id}/files",
        files={"file": ("expenses.csv", b"a,b\x00c", "text/csv")},
    )

    assert unsupported.status_code == 400
    assert bad_signature.status_code == 400
    assert empty.status_code == 400
    assert csv_with_nul.status_code == 400
    if upload_dir.exists():
        assert not any(upload_dir.rglob("*"))
    assert redis_client.llen(INGESTION_QUEUE_KEY) == 0

    small_settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=upload_dir,
        max_upload_bytes=32,
    )
    with TestClient(create_app(small_settings)) as small_client:
        workspace_small = create_workspace(small_client)
        oversize = small_client.post(
            f"/workspaces/{workspace_small}/files",
            files={"file": ("big.pdf", b"%PDF-" + b"x" * 40, "application/pdf")},
        )
    assert oversize.status_code == 413


def test_upload_to_missing_workspace_returns_404(api_client: TestClient) -> None:
    response = api_client.post(
        "/workspaces/00000000-0000-0000-0000-000000000000/files",
        files={"file": ("contract.pdf", b"%PDF-1.4\n", "application/pdf")},
    )

    assert response.status_code == 404


def test_workspace_isolation_hides_files_and_blocks_retry(
    api_client: TestClient,
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_a = create_workspace(api_client, "A")
    workspace_b = create_workspace(api_client, "B")
    file_a = upload_pdf(api_client, workspace_a)
    db_conn.execute(
        "UPDATE files SET status = 'failed', error_message = 'lỗi' WHERE id = %s",
        (file_a["id"],),
    )
    db_conn.commit()

    assert api_client.get(f"/workspaces/{workspace_b}/files").json() == []
    assert api_client.get(f"/workspaces/{workspace_b}/files/{file_a['id']}").status_code == 404
    assert (
        api_client.post(f"/workspaces/{workspace_b}/files/{file_a['id']}/retry").status_code == 404
    )


def test_failed_file_can_be_retried_and_requeued(
    api_client: TestClient,
    redis_client: redis.Redis,
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id = create_workspace(api_client)
    file_data = upload_pdf(api_client, workspace_id)
    updated = set_file_status(
        db_conn,
        workspace_id=workspace_id,
        file_id=file_data["id"],
        status="failed",
        error_message="Không đọc được tệp",
    )
    assert updated is not None
    db_conn.commit()

    failed = api_client.get(f"/workspaces/{workspace_id}/files/{file_data['id']}")
    assert failed.status_code == 200
    assert failed.json()["status"] == "failed"
    assert failed.json()["error_message"] == "Không đọc được tệp"

    retried = api_client.post(f"/workspaces/{workspace_id}/files/{file_data['id']}/retry")
    assert retried.status_code == 200
    assert retried.json()["status"] == "queued"
    assert retried.json()["error_message"] is None
    assert redis_client.llen(INGESTION_QUEUE_KEY) == 2

    conflict = api_client.post(f"/workspaces/{workspace_id}/files/{file_data['id']}/retry")
    assert conflict.status_code == 409
