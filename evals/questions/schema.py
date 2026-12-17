from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

REFUSAL_ANSWER = "Không tìm thấy thông tin này trong tài liệu của bạn"
QuestionType = Literal["document_lookup", "calculation", "mixed", "unanswerable"]
QuestionSplit = Literal["dev", "test"]
EXPECTED_TYPE_COUNTS: dict[str, int] = {
    "document_lookup": 15,
    "calculation": 15,
    "mixed": 20,
    "unanswerable": 10,
}
EXPECTED_TEST_COUNT = 15
EXPECTED_QUESTION_COUNT = 60


class Question(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^q\d{3}$")
    type: QuestionType
    question: str = Field(min_length=1)
    expected_answer: str = Field(min_length=1)
    source_file: str | None = None
    source_page: int | None = Field(default=None, ge=1)
    reference_calculation: str | None = None
    split: QuestionSplit = "dev"

    @model_validator(mode="after")
    def validate_source_rules(self) -> Question:
        needs_document = self.type in {"document_lookup", "mixed"}
        has_document = self.source_file is not None or self.source_page is not None
        if needs_document:
            if self.source_file is None or self.source_page is None:
                raise ValueError(f"{self.type} questions require source_file and source_page")
        elif has_document:
            raise ValueError(f"{self.type} questions must not have source_file or source_page")

        needs_calculation = self.type in {"calculation", "mixed"}
        if needs_calculation:
            if not self.reference_calculation:
                raise ValueError(f"{self.type} questions require reference_calculation")
        elif self.reference_calculation is not None:
            raise ValueError(f"{self.type} questions must not have reference_calculation")

        if self.type == "unanswerable" and self.expected_answer != REFUSAL_ANSWER:
            raise ValueError("unanswerable questions must use the exact refusal answer")

        return self


def load_questions(path: Path) -> list[Question]:
    questions: list[Question] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            questions.append(Question.model_validate_json(line))
        except ValidationError as exc:
            raise ValueError(f"Invalid question at line {line_number}: {exc}") from exc
    return questions


def validate_question_set(questions: Sequence[Question]) -> None:
    if len(questions) != EXPECTED_QUESTION_COUNT:
        raise ValueError(
            f"Question set must contain {EXPECTED_QUESTION_COUNT} questions, got {len(questions)}"
        )

    type_counts = Counter(question.type for question in questions)
    if dict(type_counts) != EXPECTED_TYPE_COUNTS:
        raise ValueError(
            f"Question type counts must be {EXPECTED_TYPE_COUNTS}, got {dict(type_counts)}"
        )

    test_count = sum(question.split == "test" for question in questions)
    if test_count != EXPECTED_TEST_COUNT:
        raise ValueError(
            f"test split must contain {EXPECTED_TEST_COUNT} questions, got {test_count}"
        )

    ids = [question.id for question in questions]
    if len(set(ids)) != len(ids):
        raise ValueError("Question ids must be unique")
    if ids != [f"q{index:03d}" for index in range(1, EXPECTED_QUESTION_COUNT + 1)]:
        raise ValueError("Question ids must be sequential from q001 to q060")

    normalized_questions = [question.question.strip().casefold() for question in questions]
    if len(set(normalized_questions)) != len(normalized_questions):
        raise ValueError("Question texts must be unique")
