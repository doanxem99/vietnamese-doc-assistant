from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from core.retrieval.hybrid import RetrievedChunk

REFUSAL_ANSWER = "Không tìm thấy thông tin này trong tài liệu của bạn"
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
_CITATION_MARKER_RE = re.compile(r"\[\d+\]")


class VerifierResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    passed: bool
    errors: list[str]


def normalize_numeric_token(token: str) -> str:
    text = token.strip().rstrip("%")
    if not text:
        return text
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    elif "." in text:
        parts = text.split(".")
        if len(parts) > 1 and all(len(part) == 3 for part in parts[1:]) and len(parts[0]) <= 3:
            text = "".join(parts)
    try:
        value = Decimal(text)
    except InvalidOperation:
        return token
    if value == value.to_integral_value():
        return str(int(value))
    return format(value.normalize(), "f")


def extract_numbers(text: str) -> set[str]:
    return {normalize_numeric_token(match.group(0)) for match in _NUMBER_RE.finditer(text)}


def verify_answer(
    *,
    answer: str,
    citations: Sequence[UUID],
    artifacts: Sequence[UUID],
    seen_chunks: Mapping[UUID, RetrievedChunk],
    run_python_outputs: Sequence[str],
    run_python_run_ids: Sequence[UUID],
    extra_errors: Sequence[str] = (),
) -> VerifierResult:
    errors: list[str] = list(extra_errors)
    stripped = answer.strip()
    if not stripped:
        errors.append("Câu trả lời rỗng.")

    seen_run_ids = set(run_python_run_ids)
    unknown_citations = [str(chunk_id) for chunk_id in citations if chunk_id not in seen_chunks]
    if unknown_citations:
        errors.append(
            "Trích dẫn không tồn tại trong kết quả tìm kiếm của lượt chạy này: "
            + ", ".join(unknown_citations)
        )
    unknown_artifacts = [str(run_id) for run_id in artifacts if run_id not in seen_run_ids]
    if unknown_artifacts:
        errors.append(
            "Mã artifact không đến từ run_python trong lượt chạy này: "
            + ", ".join(unknown_artifacts)
        )

    if stripped == REFUSAL_ANSWER:
        if citations or artifacts:
            errors.append("Câu trả lời từ chối không được kèm trích dẫn hoặc mã artifact.")
        return VerifierResult(passed=not errors, errors=errors)

    if not citations and not artifacts:
        errors.append("Câu trả lời cần trích dẫn tài liệu hoặc kết quả run_python.")

    allowed_numbers: set[str] = set()
    for chunk_id in citations:
        chunk = seen_chunks.get(chunk_id)
        if chunk is not None:
            allowed_numbers |= extract_numbers(chunk.text)
    for output in run_python_outputs:
        allowed_numbers |= extract_numbers(output)

    for number_token in sorted(extract_numbers(_CITATION_MARKER_RE.sub(" ", stripped))):
        if number_token not in allowed_numbers:
            errors.append(
                f"Số '{number_token}' không xuất hiện trong trích dẫn hoặc kết quả "
                "run_python của lượt chạy này."
            )

    return VerifierResult(passed=not errors, errors=errors)
