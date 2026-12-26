from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

import psycopg
import pytest

from core.llm import EmbeddingResponse
from core.models import ChunkInsert
from core.repository import (
    create_file,
    create_workspace,
    replace_chunks,
    set_file_profile,
    set_file_status,
)
from core.retrieval.hybrid import MAX_PASSAGE_CHARS, get_chunk
from core.retrieval.tools import (
    MAX_DATAFRAME_ROWS,
    MAX_READ_PAGES_CHARS,
    READ_PAGES_TRUNCATION_NOTE,
    ToolError,
    describe_table,
    list_files,
    read_pages,
    search_documents,
)


class FixedEmbedder:
    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        return EmbeddingResponse(vectors=[[1.0, 0.0, 0.0] for _ in texts])


def _make_file(
    conn: psycopg.Connection[dict[str, Any]],
    *,
    workspace_id: UUID,
    name: str,
    file_type: str,
    profile: dict[str, Any] | None = None,
) -> UUID:
    record = create_file(
        conn,
        workspace_id=workspace_id,
        original_name=name,
        file_type=file_type,
        size_bytes=100,
        storage_path=f"{workspace_id}/{name}",
    )
    if profile is not None:
        set_file_profile(conn, workspace_id=workspace_id, file_id=record.id, profile=profile)
    set_file_status(conn, workspace_id=workspace_id, file_id=record.id, status="ready")
    conn.commit()
    return record.id


def _seed_workspace(conn: psycopg.Connection[dict[str, Any]]) -> tuple[UUID, UUID, UUID, UUID]:
    workspace = create_workspace(conn, "Tools")
    contract_id = _make_file(conn, workspace_id=workspace.id, name="contract.pdf", file_type="pdf")
    replace_chunks(
        conn,
        workspace_id=workspace.id,
        file_id=contract_id,
        chunks=[
            ChunkInsert(
                page_number=1,
                section="Điều 1",
                chunk_index=0,
                content="Điều 1. Phạm vi hợp đồng",
                embedding=[1.0, 0.0, 0.0],
            ),
            ChunkInsert(
                page_number=2,
                section="Điều 2",
                chunk_index=1,
                content="Điều 2. Chiết khấu theo doanh số",
                embedding=[0.0, 1.0, 0.0],
            ),
        ],
    )
    conn.commit()

    long_text = "Nội dung dài " * 200
    long_id = _make_file(conn, workspace_id=workspace.id, name="long.pdf", file_type="pdf")
    replace_chunks(
        conn,
        workspace_id=workspace.id,
        file_id=long_id,
        chunks=[
            ChunkInsert(
                page_number=1,
                section="Điều 1",
                chunk_index=0,
                content=long_text,
                embedding=[1.0, 0.0, 0.0],
            )
        ],
    )
    conn.commit()

    sample_rows = [
        {"Ngày đặt": f"2026-01-{day:02d}", "Khách hàng": "An Nhiên"} for day in range(1, 26)
    ]
    sales_profile = {
        "sheets": [
            {
                "name": "Đơn hàng",
                "columns": ["Ngày đặt", "Khách hàng"],
                "dtypes": {"Ngày đặt": "object", "Khách hàng": "object"},
                "row_count": 3000,
                "sample_rows": sample_rows,
            }
        ]
    }
    sales_id = _make_file(
        conn,
        workspace_id=workspace.id,
        name="sales.xlsx",
        file_type="xlsx",
        profile=sales_profile,
    )
    replace_chunks(
        conn,
        workspace_id=workspace.id,
        file_id=sales_id,
        chunks=[
            ChunkInsert(
                page_number=None,
                section="Đơn hàng",
                chunk_index=0,
                content="Bảng tính Đơn hàng: 3000 dòng; các cột: Ngày đặt, Khách hàng.",
                embedding=[0.0, 0.0, 1.0],
            )
        ],
    )
    conn.commit()

    invoice_id = _make_file(conn, workspace_id=workspace.id, name="invoice.pdf", file_type="pdf")
    replace_chunks(
        conn,
        workspace_id=workspace.id,
        file_id=invoice_id,
        chunks=[
            ChunkInsert(
                page_number=1,
                section=None,
                chunk_index=0,
                content="",
                needs_ocr=True,
            )
        ],
    )
    conn.commit()
    return workspace.id, contract_id, long_id, sales_id


def test_list_files_returns_types_page_counts_and_sheet_columns(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id, _, _, _ = _seed_workspace(db_conn)

    files = list_files(db_conn, workspace_id)

    by_name = {file.name: file for file in files}
    assert set(by_name) == {"contract.pdf", "long.pdf", "sales.xlsx", "invoice.pdf"}
    assert by_name["contract.pdf"].file_type == "pdf"
    assert by_name["contract.pdf"].page_count == 2
    assert by_name["contract.pdf"].sheets == []
    assert by_name["sales.xlsx"].page_count is None
    assert len(by_name["sales.xlsx"].sheets) == 1
    assert by_name["sales.xlsx"].sheets[0].name == "Đơn hàng"
    assert by_name["sales.xlsx"].sheets[0].columns == ["Ngày đặt", "Khách hàng"]
    assert by_name["invoice.pdf"].page_count == 1


def test_search_documents_returns_truncated_passages_with_citations(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id, contract_id, _, _ = _seed_workspace(db_conn)

    results = search_documents(
        db_conn,
        workspace_id,
        FixedEmbedder(),
        "chiết khấu",
        file_filter="contract",
    )

    assert results
    assert results[0].file_id == contract_id
    assert results[0].file_name == "contract.pdf"
    assert results[0].page_number == 2
    assert results[0].section == "Điều 2"
    assert results[0].chunk_id

    long_results = search_documents(db_conn, workspace_id, FixedEmbedder(), "nội dung dài")
    assert MAX_PASSAGE_CHARS >= 1200
    assert len(long_results[0].text) == MAX_PASSAGE_CHARS


def test_search_documents_empty_query_returns_no_results(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id, _, _, _ = _seed_workspace(db_conn)
    assert search_documents(db_conn, workspace_id, FixedEmbedder(), "   ") == []


def test_read_pages_returns_full_text_in_order_and_respects_workspace(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id, _, _, _ = _seed_workspace(db_conn)
    other_workspace = create_workspace(db_conn, "Other")
    db_conn.commit()

    pages = read_pages(db_conn, workspace_id, "contract.pdf", 1, 2)
    assert [page.page_number for page in pages] == [1, 2]
    assert "Phạm vi hợp đồng" in pages[0].text
    assert "Chiết khấu theo doanh số" in pages[1].text
    assert all(page.needs_ocr is False for page in pages)
    assert len(pages[0].passage_ids) == 1
    assert len(pages[1].passage_ids) == 1
    assert (
        get_chunk(db_conn, workspace_id=workspace_id, chunk_id=pages[0].passage_ids[0]) is not None
    )

    long_pages = read_pages(db_conn, workspace_id, "long.pdf", 1, 1)
    assert len(long_pages[0].text) > 1500

    scanned = read_pages(db_conn, workspace_id, "invoice.pdf", 1, 1)
    assert scanned[0].needs_ocr is True
    assert scanned[0].text == ""

    with pytest.raises(ToolError):
        read_pages(db_conn, other_workspace.id, "contract.pdf", 1, 2)
    with pytest.raises(ToolError):
        read_pages(db_conn, workspace_id, "contract.pdf", 2, 1)


def test_read_pages_caps_result_at_12000_with_continue_note(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Long pages")
    file_id = _make_file(
        db_conn,
        workspace_id=workspace.id,
        name="long.pdf",
        file_type="pdf",
    )
    replace_chunks(
        db_conn,
        workspace_id=workspace.id,
        file_id=file_id,
        chunks=[
            ChunkInsert(
                page_number=1,
                section=None,
                chunk_index=0,
                content="A" * 9000,
                embedding=[1.0, 0.0, 0.0],
            ),
            ChunkInsert(
                page_number=2,
                section=None,
                chunk_index=1,
                content="B" * 9000,
                embedding=[1.0, 0.0, 0.0],
            ),
        ],
    )
    db_conn.commit()

    pages = read_pages(db_conn, workspace.id, "long.pdf", 1, 2)

    assert pages
    total = sum(len(page.text) for page in pages)
    assert total <= MAX_READ_PAGES_CHARS
    assert any(READ_PAGES_TRUNCATION_NOTE in page.text for page in pages)
    assert pages[0].text.startswith("A")


def test_describe_table_returns_profile_and_limits_sample_rows(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_id, _, _, _ = _seed_workspace(db_conn)
    other_workspace = create_workspace(db_conn, "Other")
    db_conn.commit()

    description = describe_table(db_conn, workspace_id, "sales.xlsx", "Đơn hàng")

    assert description.file_name == "sales.xlsx"
    assert description.sheet == "Đơn hàng"
    assert description.columns == ["Ngày đặt", "Khách hàng"]
    assert description.types == {"Ngày đặt": "object", "Khách hàng": "object"}
    assert description.row_count == 3000
    assert MAX_DATAFRAME_ROWS <= 10
    assert len(description.sample_rows) == MAX_DATAFRAME_ROWS
    assert description.detected_problems == []

    with pytest.raises(ToolError):
        describe_table(db_conn, workspace_id, "sales.xlsx", "Không có")
    with pytest.raises(ToolError):
        describe_table(db_conn, other_workspace.id, "sales.xlsx", "Đơn hàng")
