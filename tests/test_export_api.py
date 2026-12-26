from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pandas as pd
import psycopg
import pymupdf
from docx import Document
from fastapi.testclient import TestClient
from helpers import signup_user
from PIL import Image

from apps.api.config import Settings
from apps.api.main import create_app
from core.repository import (
    add_message,
    create_conversation,
    create_file,
    set_file_status,
)
from core.storage import FileStorage

TEST_DATABASE_URL = "postgresql://app:app@localhost:5432/vietnamese_doc_assistant"
TEST_REDIS_URL = "redis://localhost:6379/0"


def _png() -> bytes:
    image = Image.new("RGB", (300, 160), (11, 102, 97))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _seed_conversation(
    db_conn: psycopg.Connection[dict[str, Any]],
    *,
    workspace_id: UUID,
    artifact_root: Path,
    answer: str = "Thời hạn thanh toán là 30 ngày [1].",
) -> UUID:
    conversation = create_conversation(
        db_conn,
        workspace_id=workspace_id,
        title="Hợp đồng An Nhiên",
    )
    add_message(
        db_conn,
        conversation_id=conversation.id,
        workspace_id=workspace_id,
        role="user",
        content="Thời hạn thanh toán là bao nhiêu ngày?",
        citations=[],
        artifacts=[],
    )
    run_id = uuid4()
    artifact_dir = artifact_root / str(workspace_id) / str(run_id)
    artifact_dir.mkdir(parents=True)
    chart = _png()
    (artifact_dir / "chart.png").write_bytes(chart)
    add_message(
        db_conn,
        conversation_id=conversation.id,
        workspace_id=workspace_id,
        role="assistant",
        content=answer,
        citations=[
            {
                "chunk_id": str(uuid4()),
                "file_name": "hop_dong.pdf",
                "page_number": 3,
                "section": "Điều 2",
                "text": "Bên mua thanh toán trong vòng 30 ngày.",
            }
        ],
        artifacts=[
            {
                "run_id": str(run_id),
                "code": "print(30)",
                "stdout": "30",
                "files": [
                    {
                        "name": "chart.png",
                        "path": f"{run_id}/chart.png",
                        "media_type": "image/png",
                        "size_bytes": len(chart),
                    }
                ],
            }
        ],
    )
    db_conn.commit()
    return conversation.id


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        upload_dir=tmp_path / "uploads",
        artifact_root=tmp_path / "artifacts",
    )


def test_conversation_export_rejects_artifact_path_escape_and_symlink(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        signup_user(client, email="export-path@example.com")
        workspace = client.post("/workspaces", json={"name": "Unsafe export"}).json()
        workspace_id = UUID(workspace["id"])
        run_id = uuid4()
        artifact_dir = settings.artifact_root / str(workspace_id) / str(run_id)
        artifact_dir.mkdir(parents=True)
        secret_image = settings.artifact_root / "secret.png"
        secret_image.write_bytes(_png())
        symlink = artifact_dir / "link.png"
        symlink.symlink_to(secret_image)
        conversation = create_conversation(
            db_conn,
            workspace_id=workspace_id,
            title="Unsafe artifacts",
        )
        add_message(
            db_conn,
            conversation_id=conversation.id,
            workspace_id=workspace_id,
            role="assistant",
            content="Câu trả lời có biểu đồ.",
            citations=[],
            artifacts=[
                {
                    "run_id": str(run_id),
                    "files": [
                        {
                            "name": "escape.png",
                            "path": "../../secret.png",
                            "media_type": "image/png",
                        },
                        {
                            "name": "link.png",
                            "path": "link.png",
                            "media_type": "image/png",
                        },
                    ],
                }
            ],
        )
        db_conn.commit()
        response = client.get(
            f"/workspaces/{workspace_id}/conversations/{conversation.id}/export/docx"
        )

    assert response.status_code == 200
    document = Document(BytesIO(response.content))
    assert "Câu trả lời có biểu đồ." in "\n".join(
        paragraph.text for paragraph in document.paragraphs
    )
    assert len(document.inline_shapes) == 0


def test_conversation_export_returns_docx_and_pdf_with_citations_and_chart(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        signup_user(client, email="export-owner@example.com")
        workspace = client.post("/workspaces", json={"name": "Export workspace"}).json()
        workspace_id = UUID(workspace["id"])
        conversation_id = _seed_conversation(
            db_conn,
            workspace_id=workspace_id,
            artifact_root=settings.artifact_root,
        )
        docx_response = client.get(
            f"/workspaces/{workspace_id}/conversations/{conversation_id}/export/docx"
        )
        pdf_response = client.get(
            f"/workspaces/{workspace_id}/conversations/{conversation_id}/export/pdf"
        )

    assert docx_response.status_code == 200, docx_response.text
    assert docx_response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert "attachment" in docx_response.headers["content-disposition"]
    document = Document(BytesIO(docx_response.content))
    docx_text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "Thời hạn thanh toán là 30 ngày" in docx_text
    assert "hop_dong.pdf" in docx_text
    assert "Điều 2" in docx_text
    assert len(document.inline_shapes) == 1

    assert pdf_response.status_code == 200, pdf_response.text
    assert pdf_response.headers["content-type"] == "application/pdf"
    pdf: Any = pymupdf.open(stream=pdf_response.content, filetype="pdf")
    try:
        pdf_text = "\n".join(page.get_text() for page in pdf)
        assert "Thời hạn thanh toán là 30 ngày" in pdf_text
        assert "hop_dong.pdf" in pdf_text
        assert "Điều 2" in pdf_text
        assert sum(len(page.get_images(full=True)) for page in pdf) >= 1
    finally:
        pdf.close()


def test_artifact_download_uses_encoded_name_and_attachment_headers(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    from urllib.parse import quote

    settings = _settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        signup_user(client, email="artifact-download@example.com")
        workspace = client.post("/workspaces", json={"name": "Artifact workspace"}).json()
        workspace_id = UUID(workspace["id"])
        run_id = uuid4()
        artifact_dir = settings.artifact_root / str(workspace_id) / str(run_id)
        artifact_dir.mkdir(parents=True)
        name = "báo cáo.txt"
        (artifact_dir / name).write_bytes(b"report")
        image_name = "chart one.png"
        (artifact_dir / image_name).write_bytes(_png())

        text_url = f"/workspaces/{workspace_id}/artifacts/{run_id}/{quote(name, safe='')}"
        text_response = client.get(text_url)
        assert text_response.status_code == 200
        assert text_response.content == b"report"
        assert "attachment" in text_response.headers["content-disposition"]

        image_url = f"/workspaces/{workspace_id}/artifacts/{run_id}/{quote(image_name, safe='')}"
        image_response = client.get(image_url)
        assert image_response.status_code == 200
        assert "attachment" not in image_response.headers.get("content-disposition", "")


def test_table_export_returns_xlsx_data_and_rejects_unsupported(
    db_conn: psycopg.Connection[dict[str, Any]],
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    storage = FileStorage(settings.upload_dir)
    with TestClient(create_app(settings)) as client:
        signup_user(client, email="export-table@example.com")
        workspace = client.post("/workspaces", json={"name": "Table workspace"}).json()
        workspace_id = UUID(workspace["id"])
        file_id = uuid4()
        storage_path = storage.save(
            workspace_id=workspace_id,
            file_id=file_id,
            extension=".csv",
            content="Ngày,Số tiền\n2026-01-01,1000\n2026-01-02,2000\n".encode(),
        )
        create_file(
            db_conn,
            file_id=file_id,
            workspace_id=workspace_id,
            original_name="expenses_2026.csv",
            file_type="csv",
            size_bytes=44,
            storage_path=storage_path,
        )
        set_file_status(
            db_conn,
            workspace_id=workspace_id,
            file_id=file_id,
            status="ready",
        )
        db_conn.commit()
        response = client.get(f"/workspaces/{workspace_id}/files/{file_id}/export.xlsx")

        queued_file_id = uuid4()
        create_file(
            db_conn,
            file_id=queued_file_id,
            workspace_id=workspace_id,
            original_name="queued.csv",
            file_type="csv",
            size_bytes=10,
            storage_path=f"{workspace_id}/queued.csv",
        )
        db_conn.commit()
        not_ready = client.get(f"/workspaces/{workspace_id}/files/{queued_file_id}/export.xlsx")
        missing = client.get(f"/workspaces/{workspace_id}/files/{uuid4()}/export.xlsx")
        missing_format = client.get(
            f"/workspaces/{workspace_id}/conversations/{uuid4()}/export/txt"
        )

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    sheets = pd.read_excel(BytesIO(response.content), sheet_name=None)
    assert list(sheets) == ["expenses_2026"]
    frame = sheets["expenses_2026"]
    assert [str(value) for value in frame["Số tiền"].tolist()] == ["1000", "2000"]
    assert not_ready.status_code == 400
    assert missing.status_code == 404
    assert missing_format.status_code in {404, 422}


def test_export_endpoints_are_scoped_to_authenticated_owner(
    api_client: TestClient,
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = api_client.post("/workspaces", json={"name": "Scoped export"}).json()
    workspace_id = workspace["id"]
    conversation = create_conversation(
        db_conn,
        workspace_id=UUID(workspace_id),
        title="Private",
    )
    uploaded = api_client.post(
        f"/workspaces/{workspace_id}/files",
        files={"file": ("private.csv", b"a,b\n1,2\n", "text/csv")},
    )
    assert uploaded.status_code == 201
    file_id = uploaded.json()["id"]
    db_conn.commit()
    assert api_client.post("/auth/logout").status_code == 204
    unauth = api_client.get(
        f"/workspaces/{workspace_id}/conversations/{conversation.id}/export/pdf"
    )
    unauth_file = api_client.get(f"/workspaces/{workspace_id}/files/{file_id}/export.xlsx")
    signup_user(api_client, email="export-other@example.com")
    foreign = api_client.get(
        f"/workspaces/{workspace_id}/conversations/{conversation.id}/export/pdf"
    )
    foreign_file = api_client.get(f"/workspaces/{workspace_id}/files/{file_id}/export.xlsx")
    assert unauth.status_code == 401
    assert unauth_file.status_code == 401
    assert foreign.status_code == 404
    assert foreign_file.status_code == 404
