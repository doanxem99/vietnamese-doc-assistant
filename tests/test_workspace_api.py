from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pandas as pd
import psycopg
import redis
from fastapi.testclient import TestClient
from helpers import FixedEmbedder, ScriptedLLM, parse_sse, signup_user, tool_response

from apps.api.config import Settings
from apps.api.main import create_app
from core.agent.verifier import REFUSAL_ANSWER
from core.ingestion.profiling import profile_spreadsheet
from core.queue import INGESTION_QUEUE_KEY
from core.repository import (
    add_message,
    create_conversation,
    create_file,
    set_file_profile,
    set_file_status,
)
from core.storage import FileStorage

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
        signup_user(small_client, email="small-upload@example.com")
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


def seed_messy_csv(
    *,
    db_conn: psycopg.Connection[dict[str, Any]],
    upload_dir: Path,
    workspace_id: str,
) -> tuple[str, bytes, Path]:
    storage = FileStorage(upload_dir)
    workspace_uuid = UUID(workspace_id)
    file_id = uuid4()
    content = (
        'Ngày,Số tiền\n02/01/2026,"1.200.000 đ"\n2026-01-03,500000\n03/01/2026,"2.300.000"\n'
    ).encode()
    storage_path = storage.save(
        workspace_id=workspace_uuid,
        file_id=file_id,
        extension=".csv",
        content=content,
    )
    record = create_file(
        db_conn,
        file_id=file_id,
        workspace_id=workspace_uuid,
        original_name="expenses.csv",
        file_type="csv",
        size_bytes=len(content),
        storage_path=storage_path,
    )
    profile = profile_spreadsheet(storage.resolve(storage_path), "csv").model_dump()
    set_file_profile(
        db_conn,
        workspace_id=workspace_uuid,
        file_id=record.id,
        profile=profile,
    )
    set_file_status(
        db_conn,
        workspace_id=workspace_uuid,
        file_id=record.id,
        status="ready",
    )
    db_conn.commit()
    return str(record.id), content, storage.resolve(storage_path)


def test_file_api_exposes_detected_problems_before_cleaning(
    api_client: TestClient,
    upload_dir: Path,
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id = create_workspace(api_client, "Messy spreadsheet")
    file_id, _, _ = seed_messy_csv(
        db_conn=db_conn,
        upload_dir=upload_dir,
        workspace_id=workspace_id,
    )

    response = api_client.get(f"/workspaces/{workspace_id}/files")

    assert response.status_code == 200
    files = response.json()
    assert len(files) == 1
    assert files[0]["id"] == file_id
    assert files[0]["detected_problems"]
    assert any("Ngày" in problem for problem in files[0]["detected_problems"])
    assert any("Số tiền" in problem for problem in files[0]["detected_problems"])
    assert files[0]["clean_applied"] is False


def test_confirm_cleaning_endpoint_writes_clean_copy_and_preserves_original(
    api_client: TestClient,
    upload_dir: Path,
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id = create_workspace(api_client, "Confirm cleaning")
    file_id, original_content, original_path = seed_messy_csv(
        db_conn=db_conn,
        upload_dir=upload_dir,
        workspace_id=workspace_id,
    )

    response = api_client.post(f"/workspaces/{workspace_id}/files/{file_id}/clean")

    assert response.status_code == 200
    data = response.json()
    assert data["clean_applied"] is True
    assert data["detected_problems"]
    assert original_path.read_bytes() == original_content
    row = db_conn.execute(
        "SELECT profile FROM files WHERE id = %s",
        (file_id,),
    ).fetchone()
    assert row is not None
    profile = row["profile"]
    if isinstance(profile, str):
        profile = json.loads(profile)
    clean_path = profile["sheets"][0]["clean_csv_path"]
    assert isinstance(clean_path, str)
    clean_file = FileStorage(upload_dir).resolve(clean_path)
    assert clean_file.is_file()
    assert clean_file.parent == original_path.parent
    clean = pd.read_csv(clean_file)
    assert int(clean["Số tiền"].sum()) == 4_000_000
    assert clean["Ngày"].astype(str).str.fullmatch(r"\d{4}-\d{2}-\d{2}").all()


def test_confirm_cleaning_rejects_missing_or_invalid_files(
    api_client: TestClient,
    upload_dir: Path,
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_a = create_workspace(api_client, "Cleaning A")
    workspace_b = create_workspace(api_client, "Cleaning B")
    file_id, _, _ = seed_messy_csv(
        db_conn=db_conn,
        upload_dir=upload_dir,
        workspace_id=workspace_a,
    )

    missing = api_client.post(f"/workspaces/{workspace_a}/files/{uuid4()}/clean")
    cross_workspace = api_client.post(f"/workspaces/{workspace_b}/files/{file_id}/clean")
    queued_pdf = upload_pdf(api_client, workspace_a)
    not_spreadsheet = api_client.post(f"/workspaces/{workspace_a}/files/{queued_pdf['id']}/clean")

    assert missing.status_code == 404
    assert cross_workspace.status_code == 404
    assert not_spreadsheet.status_code == 409


def test_duplicate_upload_returns_409_and_replace_replaces_old_assets(
    api_client: TestClient,
    upload_dir: Path,
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id = create_workspace(api_client, "Replace workspace")
    first = upload_pdf(api_client, workspace_id, b"%PDF-1.4\n% old version\n")
    old_row = db_conn.execute(
        "SELECT storage_path FROM files WHERE id = %s", (first["id"],)
    ).fetchone()
    assert old_row is not None
    old_path = upload_dir / str(old_row["storage_path"])
    assert old_path.is_file()

    duplicate = api_client.post(
        f"/workspaces/{workspace_id}/files",
        files={"file": ("contract.pdf", b"%PDF-1.4\n% new version\n", "application/pdf")},
    )
    assert duplicate.status_code == 409

    replaced = api_client.post(
        f"/workspaces/{workspace_id}/files",
        files={"file": ("contract.pdf", b"%PDF-1.4\n% new version\n", "application/pdf")},
        data={"replace": "true"},
    )
    assert replaced.status_code == 201, replaced.text
    new_data = replaced.json()
    assert new_data["id"] != first["id"]
    assert api_client.get(f"/workspaces/{workspace_id}/files/{first['id']}").status_code == 404
    assert not old_path.exists()
    new_row = db_conn.execute(
        "SELECT storage_path FROM files WHERE id = %s", (new_data["id"],)
    ).fetchone()
    assert new_row is not None
    assert (upload_dir / str(new_row["storage_path"])).is_file()


def test_delete_file_removes_row_assets_and_is_workspace_scoped(
    api_client: TestClient,
    upload_dir: Path,
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id = create_workspace(api_client, "Delete file workspace")
    other_workspace_id = create_workspace(api_client, "Other delete workspace")
    uploaded = upload_pdf(api_client, workspace_id)
    row = db_conn.execute(
        "SELECT storage_path FROM files WHERE id = %s", (uploaded["id"],)
    ).fetchone()
    assert row is not None
    original = upload_dir / str(row["storage_path"])
    clean_path = Path(workspace_id) / "clean_copy.csv"
    table_path = Path(workspace_id) / "tables" / "table_copy.csv"
    for relative in (clean_path, table_path):
        target = upload_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x", encoding="utf-8")
    set_file_profile(
        db_conn,
        workspace_id=workspace_id,
        file_id=uploaded["id"],
        profile={
            "sheets": [
                {
                    "name": "CSV",
                    "columns": [],
                    "dtypes": {},
                    "row_count": 0,
                    "sample_rows": [],
                    "clean_csv_path": clean_path.as_posix(),
                    "table_csv_path": table_path.as_posix(),
                }
            ]
        },
    )
    db_conn.commit()

    cross = api_client.delete(f"/workspaces/{other_workspace_id}/files/{uploaded['id']}")
    assert cross.status_code == 404
    deleted = api_client.delete(f"/workspaces/{workspace_id}/files/{uploaded['id']}")
    assert deleted.status_code == 204
    assert api_client.get(f"/workspaces/{workspace_id}/files/{uploaded['id']}").status_code == 404
    assert not original.exists()
    assert not (upload_dir / clean_path).exists()
    assert not (upload_dir / table_path).exists()


def test_delete_conversation_and_workspace_remove_rows_and_disk_data(
    api_client: TestClient,
    upload_dir: Path,
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id = create_workspace(api_client, "Delete hierarchy workspace")
    uploaded = upload_pdf(api_client, workspace_id)
    row = db_conn.execute(
        "SELECT storage_path FROM files WHERE id = %s", (uploaded["id"],)
    ).fetchone()
    assert row is not None
    original = upload_dir / str(row["storage_path"])
    workspace_uuid = UUID(workspace_id)
    conversation = create_conversation(
        db_conn,
        workspace_id=workspace_uuid,
        title="Conversation to delete",
    )
    add_message(
        db_conn,
        conversation_id=conversation.id,
        workspace_id=workspace_uuid,
        role="user",
        content="Câu hỏi",
        citations=[],
        artifacts=[],
    )
    db_conn.commit()

    assert (
        api_client.delete(f"/workspaces/{workspace_id}/conversations/{conversation.id}").status_code
        == 204
    )
    assert (
        api_client.get(f"/workspaces/{workspace_id}/conversations/{conversation.id}").status_code
        == 404
    )
    message_count = db_conn.execute(
        "SELECT count(*) AS count FROM messages WHERE conversation_id = %s",
        (conversation.id,),
    ).fetchone()
    assert message_count is not None
    assert message_count["count"] == 0

    assert api_client.delete(f"/workspaces/{workspace_id}").status_code == 204
    assert api_client.get(f"/workspaces/{workspace_id}/files").status_code == 404
    assert not original.exists()
    assert not (upload_dir / workspace_id).exists()


def test_delete_workspace_keeps_row_when_disk_cleanup_fails(
    api_client: TestClient,
    monkeypatch: Any,
) -> None:
    workspace_id = create_workspace(api_client, "Rollback workspace")

    def fail_cleanup(self: FileStorage, workspace_id: UUID) -> None:
        del self, workspace_id
        raise OSError("disk full")

    monkeypatch.setattr(FileStorage, "delete_workspace", fail_cleanup)
    response = api_client.delete(f"/workspaces/{workspace_id}")
    assert response.status_code == 500
    assert api_client.get(f"/workspaces/{workspace_id}/files").status_code == 200


def test_refusal_names_files_that_are_not_ready(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    llm = ScriptedLLM(
        [
            tool_response(
                "final_answer",
                {"answer": REFUSAL_ANSWER, "citations": [], "artifacts": []},
            )
        ]
    )
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "uploads",
        artifact_root=tmp_path / "artifacts",
    )
    app = create_app(settings, llm=llm, embedder=FixedEmbedder())
    with TestClient(app) as client:
        signup_user(client, email="pending-refusal@example.com")
        workspace_id = create_workspace(client, "Pending refusal workspace")
        create_file(
            db_conn,
            workspace_id=UUID(workspace_id),
            original_name="pending.pdf",
            file_type="pdf",
            size_bytes=10,
            storage_path=f"{workspace_id}/pending.pdf",
        )
        db_conn.commit()

        response = client.post(
            f"/workspaces/{workspace_id}/questions",
            json={"question": "Tệp này nói gì?"},
        )
        assert response.status_code == 200, response.text
        events = parse_sse(response.text)
        done = events[-1][1]
        assert REFUSAL_ANSWER in done["answer"]
        assert "pending.pdf (queued)" in done["answer"]

        conversation_id = done["conversation_id"]
        detail = client.get(f"/workspaces/{workspace_id}/conversations/{conversation_id}")
        assert detail.status_code == 200
        assistant = detail.json()["messages"][-1]
        assert "pending.pdf (queued)" in assistant["content"]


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
