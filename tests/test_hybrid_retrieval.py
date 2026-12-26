from __future__ import annotations

import json
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest

from core.ingestion.chunking import MAX_CHUNK_CHARS, chunk_document
from core.ingestion.parsing import parse_document
from core.llm import EmbeddingResponse
from core.models import ChunkInsert
from core.repository import create_file, create_workspace, replace_chunks, set_file_status
from core.retrieval.hybrid import MAX_PASSAGE_CHARS, HybridRetriever, get_chunk
from evals.data.generate_documents import generate_documents

QUESTIONS_PATH = Path(__file__).resolve().parents[1] / "evals" / "questions" / "questions.jsonl"


@pytest.fixture(scope="module")
def generated_docs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output_dir = tmp_path_factory.mktemp("hybrid_lookup_docs")
    generate_documents(output_dir)
    return output_dir


def _load_questions() -> dict[str, dict[str, Any]]:
    rows = [
        json.loads(line)
        for line in QUESTIONS_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return {str(row["id"]): row for row in rows}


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
    assert MAX_PASSAGE_CHARS == MAX_CHUNK_CHARS
    assert len(results[0].text) == MAX_PASSAGE_CHARS
    full = get_chunk(db_conn, workspace_id=workspace.id, chunk_id=results[0].chunk_id)
    assert full is not None
    assert full.text == long_text
    assert full.file_name == "long.pdf"
    assert full.page_number == 1
    assert full.section == "Điều 1"

    other_workspace = create_workspace(db_conn, "Other")
    assert get_chunk(db_conn, workspace_id=other_workspace.id, chunk_id=results[0].chunk_id) is None


def test_keyword_search_matches_unaccented_or_terms_and_normalized_data(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    workspace = create_workspace(db_conn, "Keyword")
    file_id = _make_file(db_conn, workspace_id=workspace.id, name="contract.pdf")
    original = unicodedata.normalize(
        "NFD",
        "Ngày lập 05/03/2026, giá 1.200.000 đồng.\nTỷ lệ 0.125.",
    )
    _add_chunks(
        db_conn,
        workspace_id=workspace.id,
        file_id=file_id,
        chunks=[
            ChunkInsert(
                page_number=1,
                section="Điều 1",
                chunk_index=0,
                content=original,
                embedding=None,
            ),
            ChunkInsert(
                page_number=2,
                section="Điều 2",
                chunk_index=1,
                content="Thời hạn thanh toán là 30 ngày.",
                embedding=None,
            ),
        ],
    )
    retriever = HybridRetriever(db_conn, FixedEmbedder([1.0, 0.0, 0.0]))

    dated = retriever.search(workspace.id, "ngay lap 05/03/2026 gia 1.200.000")
    assert dated
    assert dated[0].page_number == 1
    assert dated[0].text == unicodedata.normalize("NFC", original)
    assert "05/03/2026" in dated[0].text
    assert "1.200.000" in dated[0].text
    stored = db_conn.execute(
        "SELECT search_text FROM chunks WHERE id = %s",
        (dated[0].chunk_id,),
    ).fetchone()
    assert stored is not None
    assert "2026-03-05" in stored["search_text"]
    assert "1200000" in stored["search_text"]
    assert "0125" in stored["search_text"]
    assert "hop dong" not in stored["search_text"]

    unaccented = retriever.search(workspace.id, "thoi han thanh toan")
    assert unaccented
    assert unaccented[0].page_number == 2

    either_term = retriever.search(workspace.id, "05/03/2026 thời hạn")
    assert {result.page_number for result in either_term} == {1, 2}


def test_keyword_search_finds_all_six_dev_lookup_sources(
    db_conn: psycopg.Connection[dict[str, Any]],
    generated_docs: Path,
) -> None:
    wanted = {"q002", "q003", "q005", "q006", "q008", "q009"}
    questions = {qid: row for qid, row in _load_questions().items() if qid in wanted}
    assert set(questions) == wanted
    workspace = create_workspace(db_conn, "Dev lookup")
    db_conn.commit()
    for question in questions.values():
        file_name = str(question["source_file"])
        file_type = Path(file_name).suffix.lstrip(".")
        file_id = _make_file(
            db_conn, workspace_id=workspace.id, name=file_name, file_type=file_type
        )
        parsed = parse_document(generated_docs / file_name, file_type)
        _add_chunks(
            db_conn,
            workspace_id=workspace.id,
            file_id=file_id,
            chunks=[
                ChunkInsert(
                    page_number=chunk.page_number,
                    section=chunk.section,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    embedding=None,
                    needs_ocr=chunk.needs_ocr,
                )
                for chunk in chunk_document(parsed)
            ],
        )
    retriever = HybridRetriever(db_conn, FixedEmbedder([1.0, 0.0, 0.0]))

    for question in questions.values():
        results = retriever.search(workspace.id, str(question["question"]), limit=5)
        assert any(
            result.file_name == question["source_file"]
            and result.page_number == question["source_page"]
            for result in results
        ), question["id"]


def test_template_contracts_keyword_search_returns_right_customer_clause(
    db_conn: psycopg.Connection[dict[str, Any]],
) -> None:
    names = [
        ("Bình Minh", "binh_minh"),
        ("Hồng Phúc", "hong_phuc"),
        ("An Nhiên", "an_nhien"),
        ("Minh Tâm", "minh_tam"),
        ("Phú Thịnh", "phu_thinh"),
        ("Đông Á", "dong_a"),
        ("Nam Việt", "nam_viet"),
        ("Kim Long", "kim_long"),
        ("Hoàng Gia", "hoang_gia"),
        ("Thái Bình", "thai_binh"),
        ("Tân Phát", "tan_phat"),
        ("Vạn Xuân", "van_xuan"),
    ]
    workspace = create_workspace(db_conn, "Template contracts")
    db_conn.commit()
    for index, (name, key) in enumerate(names):
        file_name = f"customer_contract_{key}.pdf"
        file_id = _make_file(db_conn, workspace_id=workspace.id, name=file_name)
        _add_chunks(
            db_conn,
            workspace_id=workspace.id,
            file_id=file_id,
            chunks=[
                ChunkInsert(
                    page_number=1,
                    section="Điều 1",
                    chunk_index=0,
                    content=(
                        f"Điều 1. Phạm vi hợp đồng\nHợp đồng nguyên tắc với khách hàng {name}."
                    ),
                    embedding=None,
                ),
                ChunkInsert(
                    page_number=2,
                    section="Điều 2. Chiết khấu theo doanh số",
                    chunk_index=1,
                    content=(
                        "Điều 2. Chiết khấu theo doanh số\n"
                        "Mức chiết khấu áp dụng theo tổng doanh số thanh toán trong tháng:\n"
                        f"Từ 150.000.001 đến 400.000.000 đồng: {7 + index % 3}%\n"
                        "Chiết khấu được ghi nhận vào kỳ thanh toán kế tiếp."
                    ),
                    embedding=None,
                ),
                ChunkInsert(
                    page_number=3,
                    section="Điều 3. Thời hạn thanh toán",
                    chunk_index=2,
                    content=(
                        "Điều 3. Thời hạn thanh toán\n"
                        f"Bên B thanh toán trong thời hạn {15 + index} ngày."
                    ),
                    embedding=None,
                ),
            ],
        )
    retriever = HybridRetriever(db_conn, FixedEmbedder([1.0, 0.0, 0.0]))

    for name, key in names:
        query = (
            f"Khách hàng {name} được chiết khấu bao nhiêu phần trăm "
            "khi doanh số thanh toán tháng đạt 200.000.000 đồng?"
        )
        results = retriever.search(workspace.id, query, limit=5)
        assert results
        assert results[0].file_name == f"customer_contract_{key}.pdf"
        assert results[0].page_number == 2
