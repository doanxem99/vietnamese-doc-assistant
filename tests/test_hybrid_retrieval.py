from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

import psycopg

from core.llm import EmbeddingResponse
from core.models import ChunkInsert
from core.repository import create_file, create_workspace, replace_chunks, set_file_status
from core.retrieval.hybrid import MAX_PASSAGE_CHARS, HybridRetriever, get_chunk


class FixedEmbedder:
    def __init__(self, vector: list[float]) -> None:
        self.vector = vector
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        self.calls.append(list(texts))
        return EmbeddingResponse(vectors=[self.vector for _ in texts])


def _make_file(
    conn: psycopg.Connection[dict[str, Any]],
    *,
    workspace_id: UUID,
    name: str,
    file_type: str = "pdf",
) -> UUID:
    record = create_file(
        conn,
        workspace_id=workspace_id,
        original_name=name,
        file_type=file_type,
        size_bytes=100,
        storage_path=f"{workspace_id}/{name}",
    )
    set_file_status(conn, workspace_id=workspace_id, file_id=record.id, status="ready")
    conn.commit()
    return record.id


def _add_chunks(
    conn: psycopg.Connection[dict[str, Any]],
    *,
    workspace_id: UUID,
    file_id: UUID,
    chunks: list[ChunkInsert],
) -> None:
    replace_chunks(conn, workspace_id=workspace_id, file_id=file_id, chunks=chunks)
    conn.commit()


def test_hybrid_ranking_boosts_keyword_match_and_returns_metadata(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Hybrid")
    file_id = _make_file(db_conn, workspace_id=workspace.id, name="contracts.pdf")
    _add_chunks(
        db_conn,
        workspace_id=workspace.id,
        file_id=file_id,
        chunks=[
            ChunkInsert(
                page_number=3,
                section="Điều 3",
                chunk_index=0,
                content="Thời hạn thanh toán của khách hàng An Nhiên là 30 ngày",
                embedding=[1.0, 0.0, 0.0],
            ),
            ChunkInsert(
                page_number=2,
                section="Điều 2",
                chunk_index=1,
                content="Chiết khấu của khách hàng Bình Minh là 7%",
                embedding=[0.0, 1.0, 0.0],
            ),
            ChunkInsert(
                page_number=1,
                section="Điều 1",
                chunk_index=2,
                content="Chính sách đổi trả hàng trong vòng 7 ngày",
                embedding=[0.0, 0.0, 1.0],
            ),
        ],
    )
    retriever = HybridRetriever(db_conn, FixedEmbedder([1.0, 0.0, 0.0]))

    results = retriever.search(workspace.id, "chiết khấu")

    assert results
    top = results[0]
    assert top.file_name == "contracts.pdf"
    assert top.file_id == file_id
    assert top.page_number == 2
    assert top.section == "Điều 2"
    assert "Chiết khấu" in top.text
    assert top.score > results[1].score

    payment_results = retriever.search(workspace.id, "thời hạn thanh toán")
    assert payment_results[0].page_number == 3
    assert "30 ngày" in payment_results[0].text


def test_hybrid_search_filters_by_workspace_and_filename(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace_a = create_workspace(db_conn, "A")
    workspace_b = create_workspace(db_conn, "B")
    file_a = _make_file(db_conn, workspace_id=workspace_a.id, name="contracts.pdf")
    file_policy = _make_file(db_conn, workspace_id=workspace_a.id, name="policy.pdf")
    file_b = _make_file(db_conn, workspace_id=workspace_b.id, name="contracts.pdf")
    _add_chunks(
        db_conn,
        workspace_id=workspace_a.id,
        file_id=file_a,
        chunks=[
            ChunkInsert(
                page_number=1,
                section="Điều 1",
                chunk_index=0,
                content="Hợp đồng của khách hàng An Nhiên",
                embedding=[1.0, 0.0, 0.0],
            )
        ],
    )
    _add_chunks(
        db_conn,
        workspace_id=workspace_a.id,
        file_id=file_policy,
        chunks=[
            ChunkInsert(
                page_number=1,
                section="Điều 1",
                chunk_index=0,
                content="Chính sách đổi trả hàng trong vòng 7 ngày",
                embedding=[0.0, 0.0, 1.0],
            )
        ],
    )
    _add_chunks(
        db_conn,
        workspace_id=workspace_b.id,
        file_id=file_b,
        chunks=[
            ChunkInsert(
                page_number=1,
                section="Điều 1",
                chunk_index=0,
                content="Hợp đồng của khách hàng Bình Minh",
                embedding=[1.0, 0.0, 0.0],
            )
        ],
    )
    retriever = HybridRetriever(db_conn, FixedEmbedder([1.0, 0.0, 0.0]))

    results_a = retriever.search(workspace_a.id, "hợp đồng")
    file_ids_a = {result.file_id for result in results_a}
    assert file_a in file_ids_a
    assert file_b not in file_ids_a
    assert results_a[0].file_id == file_a
    results_b = retriever.search(workspace_b.id, "hợp đồng")
    assert {result.file_id for result in results_b} == {file_b}

    filtered = retriever.search(workspace_a.id, "đổi trả", file_filter="policy")
    assert {result.file_id for result in filtered} == {file_policy}
    assert filtered[0].page_number == 1


def test_hybrid_search_returns_empty_for_empty_query_or_empty_workspace(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Empty")
    retriever = HybridRetriever(db_conn, FixedEmbedder([1.0, 0.0, 0.0]))

    assert retriever.search(workspace.id, "   ") == []
    assert retriever.search(workspace.id, "bất kỳ") == []


def test_search_truncates_passages_but_get_chunk_returns_full_text(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Truncate")
    file_id = _make_file(db_conn, workspace_id=workspace.id, name="long.pdf")
    long_text = "Nội dung dài " * 200
    _add_chunks(
        db_conn,
        workspace_id=workspace.id,
        file_id=file_id,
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
    retriever = HybridRetriever(db_conn, FixedEmbedder([1.0, 0.0, 0.0]))

    results = retriever.search(workspace.id, "nội dung dài")

    assert len(results) == 1
    assert MAX_PASSAGE_CHARS <= 1000
    assert len(results[0].text) == MAX_PASSAGE_CHARS
    full = get_chunk(db_conn, workspace_id=workspace.id, chunk_id=results[0].chunk_id)
    assert full is not None
    assert full.text == long_text
    assert full.file_name == "long.pdf"
    assert full.page_number == 1
    assert full.section == "Điều 1"

    other_workspace = create_workspace(db_conn, "Other")
    assert get_chunk(db_conn, workspace_id=other_workspace.id, chunk_id=results[0].chunk_id) is None
