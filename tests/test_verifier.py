from __future__ import annotations

from datetime import date
from uuid import uuid4

import pytest

from core.agent.self_check import prune_citations, self_check_answer
from core.agent.verifier import REFUSAL_ANSWER, verify_answer
from core.retrieval.hybrid import RetrievedChunk


def make_chunk(text: str) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=uuid4(),
        file_id=uuid4(),
        file_name="contract.pdf",
        page_number=3,
        section="Điều 3",
        text=text,
        score=1.0,
    )


def test_verifier_accepts_cited_document_answer() -> None:
    chunk = make_chunk("Thời hạn thanh toán là 30 ngày.")

    result = verify_answer(
        answer="Thời hạn thanh toán là 30 ngày [1].",
        citations=[chunk.chunk_id],
        artifacts=[],
        seen_chunks={chunk.chunk_id: chunk},
        run_python_outputs=[],
        run_python_run_ids=[],
    )

    assert result.passed is True
    assert result.errors == []


def test_verifier_rejects_unknown_citation_and_missing_evidence() -> None:
    unknown = verify_answer(
        answer="Thời hạn là 30 ngày.",
        citations=[uuid4()],
        artifacts=[],
        seen_chunks={},
        run_python_outputs=[],
        run_python_run_ids=[],
    )
    assert unknown.passed is False
    assert any("Trích dẫn" in error for error in unknown.errors)

    missing = verify_answer(
        answer="Thời hạn là 30 ngày.",
        citations=[],
        artifacts=[],
        seen_chunks={},
        run_python_outputs=[],
        run_python_run_ids=[],
    )
    assert missing.passed is False
    assert any(
        "trích dẫn" in error.lower() or "tính toán" in error.lower() for error in missing.errors
    )


def test_verifier_accepts_numbers_from_run_python_and_rejects_unknown_numbers() -> None:
    run_id = uuid4()
    passed = verify_answer(
        answer="Doanh thu là 3.136.217.000 đồng.",
        citations=[],
        artifacts=[run_id],
        seen_chunks={},
        run_python_outputs=["3136217000\n"],
        run_python_run_ids=[run_id],
    )
    assert passed.passed is True

    failed = verify_answer(
        answer="Doanh thu là 9.999.999.999 đồng.",
        citations=[],
        artifacts=[run_id],
        seen_chunks={},
        run_python_outputs=["3136217000\n"],
        run_python_run_ids=[run_id],
    )
    assert failed.passed is False
    assert any("999" in error or "Số" in error for error in failed.errors)


def test_verifier_rejects_unknown_artifact() -> None:
    result = verify_answer(
        answer="Doanh thu là 100 đồng.",
        citations=[],
        artifacts=[uuid4()],
        seen_chunks={},
        run_python_outputs=["100\n"],
        run_python_run_ids=[uuid4()],
    )

    assert result.passed is False
    assert any("artifact" in error.lower() or "mã" in error.lower() for error in result.errors)


def test_verifier_accepts_exact_refusal_without_evidence() -> None:
    passed = verify_answer(
        answer=REFUSAL_ANSWER,
        citations=[],
        artifacts=[],
        seen_chunks={},
        run_python_outputs=[],
        run_python_run_ids=[],
    )
    assert passed.passed is True

    failed = verify_answer(
        answer=REFUSAL_ANSWER,
        citations=[uuid4()],
        artifacts=[],
        seen_chunks={},
        run_python_outputs=[],
        run_python_run_ids=[],
    )
    assert failed.passed is False


def test_verifier_accepts_vietnamese_formatted_number_from_cited_chunk() -> None:
    chunk = make_chunk("Giá sản phẩm là 1.200.000 đồng.")

    result = verify_answer(
        answer="Giá sản phẩm là 1.200.000 đồng [1].",
        citations=[chunk.chunk_id],
        artifacts=[],
        seen_chunks={chunk.chunk_id: chunk},
        run_python_outputs=[],
        run_python_run_ids=[],
    )

    assert result.passed is True


def test_self_check_rejects_citation_marker_without_matching_citation() -> None:
    chunk = make_chunk("Thời hạn thanh toán là 30 ngày.")

    result = self_check_answer(
        answer="Thời hạn thanh toán là 30 ngày [2].",
        citations=[chunk.chunk_id],
        artifacts=[],
        seen_chunks={chunk.chunk_id: chunk},
        run_python_outputs=[],
        run_python_run_ids=[],
    )

    assert result.passed is False
    assert any("[2]" in error for error in result.errors)


def test_self_check_accepts_answer_within_citation_count() -> None:
    chunk = make_chunk("Thời hạn thanh toán là 30 ngày.")

    result = self_check_answer(
        answer="Thời hạn thanh toán là 30 ngày [1].",
        citations=[chunk.chunk_id],
        artifacts=[],
        seen_chunks={chunk.chunk_id: chunk},
        run_python_outputs=[],
        run_python_run_ids=[],
    )

    assert result.passed is True


def test_prune_citations_drops_unsupported_chunk_and_renumbers_markers() -> None:
    relevant = make_chunk("Thời hạn thanh toán là 30 ngày.")
    unrelated = make_chunk("Điều 8. Bảo mật thông tin nội bộ.")

    answer, citations = prune_citations(
        "Thời hạn thanh toán là 30 ngày [1][2].",
        [relevant.chunk_id, unrelated.chunk_id],
        {relevant.chunk_id: relevant, unrelated.chunk_id: unrelated},
    )

    assert citations == [relevant.chunk_id]
    assert answer == "Thời hạn thanh toán là 30 ngày [1]."


def test_prune_citations_renumbers_kept_citation_after_middle_drop() -> None:
    first = make_chunk("Thời hạn thanh toán là 30 ngày.")
    middle = make_chunk("Điều 8. Bảo mật thông tin nội bộ.")
    last = make_chunk("Giá sản phẩm là 1.200.000 đồng.")

    answer, citations = prune_citations(
        "Thời hạn là 30 ngày [1]; giá là 1.200.000 đồng [3].",
        [first.chunk_id, middle.chunk_id, last.chunk_id],
        {
            first.chunk_id: first,
            middle.chunk_id: middle,
            last.chunk_id: last,
        },
    )

    assert citations == [first.chunk_id, last.chunk_id]
    assert answer == "Thời hạn là 30 ngày [1]; giá là 1.200.000 đồng [2]."


@pytest.mark.parametrize(
    ("evidence", "answer", "question", "expected"),
    [
        ("843075000", "Doanh thu tháng 3/2026 là 843.075.000 đồng", "tháng 3/2026", True),
        ("30 ngày; 0,05%", "1. Thời hạn 30 ngày\n2. Tỷ lệ 0,05%", "", True),
        ("72549180", "khoảng 72,5 triệu đồng", "", True),
        ("0.125", "tăng 12,5%", "", True),
        ("60574720", "60,574,720 đồng", "", True),
        ("12345678.6666", "12.345.679 đồng", "", True),
        ("-5000000", "lỗ 5.000.000 đồng", "", True),
        ("-5000000", "lại 5.000.000 đồng", "", False),
        ("0.125", "tăng 125%", "", False),
        ("12.345", "12.345 kg", "", False),
        ("500000", "Năm 2025 đạt 500.000 đồng", "năm 2026", False),
    ],
)
def test_verifier_number_rules_table(
    evidence: str,
    answer: str,
    question: str,
    expected: bool,
) -> None:
    if "%" in evidence or "ngày" in evidence:
        chunk = make_chunk(evidence)
        result = verify_answer(
            answer=answer,
            question=question,
            citations=[chunk.chunk_id],
            artifacts=[],
            seen_chunks={chunk.chunk_id: chunk},
            run_python_outputs=[],
            run_python_run_ids=[],
        )
    else:
        run_id = uuid4()
        result = verify_answer(
            answer=answer,
            question=question,
            citations=[],
            artifacts=[run_id],
            seen_chunks={},
            run_python_outputs=[evidence],
            run_python_run_ids=[run_id],
        )
    assert result.passed is expected, result.errors


def test_verifier_accepts_question_and_citation_metadata_numbers() -> None:
    chunk = make_chunk("Điều 3. Thời hạn thanh toán là 30 ngày.")
    result = verify_answer(
        answer="Hợp đồng customer_contract_an_nhien.pdf trang 3 nêu 30 ngày.",
        question="Hợp đồng An Nhiên 2026 ghi bao nhiêu ngày?",
        citations=[chunk.chunk_id],
        artifacts=[],
        seen_chunks={chunk.chunk_id: chunk},
        run_python_outputs=[],
        run_python_run_ids=[],
    )
    assert result.passed is True, result.errors


def test_verifier_allows_vietnam_today_date_numbers() -> None:
    chunk = make_chunk("Hợp đồng có hiệu lực từ năm 2026.")

    with_today = verify_answer(
        answer="Hôm nay là ngày 26/12/2026 [1].",
        citations=[chunk.chunk_id],
        artifacts=[],
        seen_chunks={chunk.chunk_id: chunk},
        run_python_outputs=[],
        run_python_run_ids=[],
        today=date(2026, 12, 26),
    )
    assert with_today.passed is True, with_today.errors

    without_today = verify_answer(
        answer="Hôm nay là ngày 26/12/2026 [1].",
        citations=[chunk.chunk_id],
        artifacts=[],
        seen_chunks={chunk.chunk_id: chunk},
        run_python_outputs=[],
        run_python_run_ids=[],
    )
    assert without_today.passed is False

    self_checked = self_check_answer(
        answer="Hôm nay là ngày 26/12/2026 [1].",
        citations=[chunk.chunk_id],
        artifacts=[],
        seen_chunks={chunk.chunk_id: chunk},
        run_python_outputs=[],
        run_python_run_ids=[],
        today=date(2026, 12, 26),
    )
    assert self_checked.passed is True, self_checked.errors


def test_prune_citations_keeps_at_least_one_citation_for_answer() -> None:
    chunk = make_chunk("Chính sách nghỉ phép hằng năm.")

    answer, citations = prune_citations(
        "Kết quả là 99 [1].",
        [chunk.chunk_id],
        {chunk.chunk_id: chunk},
    )

    assert citations == [chunk.chunk_id]
    assert answer == "Kết quả là 99 [1]."
