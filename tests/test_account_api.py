from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from fastapi.testclient import TestClient
from helpers import signup_user

from apps.api.config import Settings
from apps.api.main import create_app
from core.auth import hash_password
from core.models import ChunkInsert
from core.repository import (
    add_message,
    append_agent_trace,
    create_conversation,
    create_file,
    create_run_log,
    create_user,
    create_workspace,
    replace_chunks,
    upsert_feedback,
)
from core.storage import FileStorage

TEST_DATABASE_URL = "postgresql://app:app@localhost:5432/vietnamese_doc_assistant"
TEST_REDIS_URL = "redis://localhost:6379/0"


def _count(
    db_conn: psycopg.Connection[dict[str, object]],
    table: str,
    *,
    column: str,
    value: UUID,
) -> int:
    row = db_conn.execute(
        f"SELECT count(*) AS count FROM {table} WHERE {column} = %s", (value,)
    ).fetchone()
    assert row is not None
    count = row["count"]
    assert isinstance(count, int)
    return count


def test_delete_account_removes_all_owned_rows_and_files_but_not_other_user(
    db_conn: psycopg.Connection[dict[str, object]],
    tmp_path: Path,
) -> None:
    upload_dir = tmp_path / "uploads"
    artifact_root = tmp_path / "artifacts"
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=upload_dir,
        artifact_root=artifact_root,
    )
    storage = FileStorage(upload_dir)
    with TestClient(create_app(settings)) as client:
        user_a = signup_user(client, email="delete-a@example.com")
        user_a_id = UUID(user_a["id"])
        created = client.post("/workspaces", json={"name": "Workspace A"})
        assert created.status_code == 201
        workspace_a = UUID(created.json()["id"])

        file_a_id = uuid4()
        upload_path_a = storage.save(
            workspace_id=workspace_a,
            file_id=file_a_id,
            extension=".pdf",
            content=b"%PDF-1.4\n% delete me\n",
        )
        file_a = create_file(
            db_conn,
            file_id=file_a_id,
            workspace_id=workspace_a,
            original_name="contract.pdf",
            file_type="pdf",
            size_bytes=18,
            storage_path=upload_path_a,
        )
        replace_chunks(
            db_conn,
            workspace_id=workspace_a,
            file_id=file_a.id,
            chunks=[
                ChunkInsert(
                    page_number=1,
                    chunk_index=0,
                    content="Nội dung riêng tư.",
                    embedding=[1.0, 0.0, 0.0],
                )
            ],
        )
        run_id = uuid4()
        create_run_log(
            db_conn,
            run_id=run_id,
            workspace_id=workspace_a,
            question="Câu hỏi riêng tư?",
        )
        append_agent_trace(
            db_conn,
            run_id=run_id,
            workspace_id=workspace_a,
            step_index=0,
            event_type="test",
            payload={"secret": "A"},
        )
        upsert_feedback(
            db_conn,
            workspace_id=workspace_a,
            run_id=run_id,
            rating=1,
            note="Ghi chú A",
        )
        conversation = create_conversation(
            db_conn,
            workspace_id=workspace_a,
            title="Lịch sử A",
        )
        add_message(
            db_conn,
            conversation_id=conversation.id,
            workspace_id=workspace_a,
            role="assistant",
            content="Câu trả lời A",
            citations=[{"file_name": "contract.pdf"}],
            artifacts=[],
            run_id=run_id,
        )
        artifact_dir_a = artifact_root / str(workspace_a) / str(run_id)
        artifact_dir_a.mkdir(parents=True)
        (artifact_dir_a / "chart.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        staging_file = artifact_root / "_sandbox_data" / str(workspace_a) / "run" / "copy.pdf"
        staging_file.parent.mkdir(parents=True)
        staging_file.write_bytes(b"staged copy")

        user_b = create_user(
            db_conn,
            email="delete-b@example.com",
            password_hash=hash_password("mat-khau-du-8"),
        )
        workspace_b = create_workspace(db_conn, "Workspace B", owner_user_id=user_b.id)
        file_b_id = uuid4()
        upload_path_b = storage.save(
            workspace_id=workspace_b.id,
            file_id=file_b_id,
            extension=".pdf",
            content=b"%PDF-1.4\n% keep me\n",
        )
        create_file(
            db_conn,
            file_id=file_b_id,
            workspace_id=workspace_b.id,
            original_name="keep.pdf",
            file_type="pdf",
            size_bytes=16,
            storage_path=upload_path_b,
        )
        artifact_dir_b = artifact_root / str(workspace_b.id) / str(run_id)
        artifact_dir_b.mkdir(parents=True)
        (artifact_dir_b / "keep.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        db_conn.commit()

        deleted = client.delete("/auth/account")

        assert deleted.status_code == 204
        assert "vda_session=" in deleted.headers["set-cookie"]
        assert client.get("/auth/me").status_code == 401
        for table, column, value in (
            ("sessions", "user_id", user_a_id),
            ("workspaces", "owner_user_id", user_a_id),
            ("files", "workspace_id", workspace_a),
            ("chunks", "workspace_id", workspace_a),
            ("conversations", "workspace_id", workspace_a),
            ("messages", "workspace_id", workspace_a),
            ("feedback", "workspace_id", workspace_a),
            ("run_logs", "workspace_id", workspace_a),
            ("agent_traces", "workspace_id", workspace_a),
        ):
            assert _count(db_conn, table, column=column, value=value) == 0
        assert _count(db_conn, "users", column="id", value=user_a_id) == 0
        assert not (upload_dir / str(workspace_a)).exists()
        assert not (artifact_root / str(workspace_a)).exists()
        assert not (artifact_root / "_sandbox_data").exists()
        assert (upload_dir / str(workspace_b.id)).exists()
        assert (artifact_root / str(workspace_b.id)).exists()
        assert _count(db_conn, "users", column="id", value=user_b.id) == 1
        assert _count(db_conn, "workspaces", column="owner_user_id", value=user_b.id) == 1


def test_api_startup_clears_stale_sandbox_staging(tmp_path: Path) -> None:
    artifact_root = tmp_path / "artifacts"
    stale = artifact_root / "_sandbox_data" / "leaked-workspace" / "run" / "contract.pdf"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"stale copy")
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "uploads",
        artifact_root=artifact_root,
    )

    with TestClient(create_app(settings)) as client:
        assert client.get("/health").status_code == 200

    assert not (artifact_root / "_sandbox_data").exists()


def test_delete_account_requires_login(
    db_conn: psycopg.Connection[dict[str, object]],
    tmp_path: Path,
) -> None:
    del db_conn
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "uploads",
        artifact_root=tmp_path / "artifacts",
    )
    with TestClient(create_app(settings)) as client:
        response = client.delete("/auth/account")
    assert response.status_code == 401
