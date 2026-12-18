import json
from pathlib import Path

import pymupdf
import pytest
from pydantic import ValidationError

from evals.data.generate_documents import generate_documents
from evals.data.generate_questions import generate_questions, write_questions
from evals.questions.schema import (
    REFUSAL_ANSWER,
    Question,
    load_questions,
    validate_question_set,
)

QUESTION_FILE = Path(__file__).resolve().parents[1] / "evals" / "questions" / "questions.jsonl"


@pytest.fixture(scope="module")
def generated_docs_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output_dir = tmp_path_factory.mktemp("question_source_documents")
    generate_documents(output_dir)
    return output_dir


def test_committed_question_file_is_valid() -> None:
    questions = load_questions(QUESTION_FILE)
    validate_question_set(questions)

    assert len(questions) == 60
    counts = {
        question_type: 0
        for question_type in ("document_lookup", "calculation", "mixed", "unanswerable")
    }
    for question in questions:
        counts[question.type] += 1
    assert counts == {
        "document_lookup": 15,
        "calculation": 15,
        "mixed": 20,
        "unanswerable": 10,
    }
    assert sum(question.split == "test" for question in questions) == 15


def test_ids_and_questions_are_unique() -> None:
    questions = load_questions(QUESTION_FILE)

    assert len({question.id for question in questions}) == 60
    assert len({question.question.casefold() for question in questions}) == 60
    assert [question.id for question in questions] == [f"q{index:03d}" for index in range(1, 61)]


def test_source_rules_match_question_type() -> None:
    questions = load_questions(QUESTION_FILE)

    for question in questions:
        if question.type == "document_lookup":
            assert question.source_file is not None
            assert question.source_page is not None
            assert question.reference_calculation is None
        elif question.type == "calculation":
            assert question.source_file is None
            assert question.source_page is None
            assert question.reference_calculation
        elif question.type == "mixed":
            assert question.source_file is not None
            assert question.source_page is not None
            assert question.reference_calculation
        else:
            assert question.source_file is None
            assert question.source_page is None
            assert question.reference_calculation is None
            assert question.expected_answer == REFUSAL_ANSWER


def test_question_sources_exist_and_pages_are_valid(generated_docs_dir: Path) -> None:
    questions = load_questions(QUESTION_FILE)

    for question in questions:
        if question.source_file is None:
            continue
        path = generated_docs_dir / question.source_file
        assert path.is_file(), question.id
        assert question.source_page is not None
        if path.suffix == ".pdf":
            with pymupdf.open(path) as document:
                assert 1 <= question.source_page <= document.page_count, question.id
        else:
            assert question.source_page == 1, question.id


def test_document_lookup_answers_appear_on_source_pages(generated_docs_dir: Path) -> None:
    questions = load_questions(QUESTION_FILE)

    for question in questions:
        if question.type != "document_lookup":
            continue
        assert question.source_file is not None
        assert question.source_page is not None
        if question.source_file.startswith("invoice_"):
            continue
        path = generated_docs_dir / question.source_file
        if path.suffix == ".pdf":
            with pymupdf.open(path) as document:
                page_text = document[question.source_page - 1].get_text()
        else:
            from docx import Document

            document = Document(str(path))
            page_text = "\n".join(paragraph.text for paragraph in document.paragraphs)
            for table in document.tables:
                for row in table.rows:
                    page_text += "\n" + "\n".join(cell.text for cell in row.cells)
        assert question.expected_answer in page_text, question.id


def test_schema_rejects_invalid_questions_and_sets() -> None:
    with pytest.raises(ValidationError):
        Question(
            id="q001",
            type="document_lookup",
            question="Thiếu nguồn?",
            expected_answer="Không rõ",
            source_file=None,
            source_page=None,
            reference_calculation=None,
            split="dev",
        )

    with pytest.raises(ValidationError):
        Question(
            id="q001",
            type="unanswerable",
            question="Không có trong tài liệu?",
            expected_answer="Câu trả lời bịa đặt",
            source_file=None,
            source_page=None,
            reference_calculation=None,
            split="dev",
        )

    questions = generate_questions()
    with pytest.raises(ValueError, match="60"):
        validate_question_set(questions[:-1])
    with pytest.raises(ValueError, match="test"):
        validate_question_set(
            [question.model_copy(update={"split": "dev"}) for question in questions]
        )


def test_mixed_discount_answers_apply_monthly_tiers() -> None:
    questions = {question.id: question for question in load_questions(QUESTION_FILE)}

    assert questions["q031"].expected_answer == "57.566.130 đồng"
    assert questions["q035"].expected_answer == "55.244.700 đồng"
    assert questions["q039"].expected_answer == "66.138.080 đồng"

    discount_questions = [
        question
        for question in questions.values()
        if question.type == "mixed" and "chiết khấu" in question.question
    ]
    assert len(discount_questions) == 12
    for question in discount_questions:
        assert question.source_page == 2
        reference = question.reference_calculation or ""
        assert "theo tổng doanh số thanh toán trong tháng" in reference
        assert reference.count("mức chiết khấu") == 4
        assert reference.count("giảm giá") == 4


def test_generated_questions_are_deterministic_and_match_committed_file(tmp_path: Path) -> None:
    first = tmp_path / "first.jsonl"
    second = tmp_path / "second.jsonl"

    write_questions(first, generate_questions())
    write_questions(second, generate_questions())

    assert first.read_bytes() == second.read_bytes()
    assert first.read_bytes() == QUESTION_FILE.read_bytes()
    assert [json.loads(line)["id"] for line in first.read_text(encoding="utf-8").splitlines()] == [
        f"q{index:03d}" for index in range(1, 61)
    ]
