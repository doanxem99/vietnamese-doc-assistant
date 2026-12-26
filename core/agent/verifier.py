from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from core.retrieval.hybrid import RetrievedChunk

REFUSAL_ANSWER = "Không tìm thấy thông tin này trong tài liệu của bạn"
UNVERIFIED_ANSWER_NOTICE = (
    "Chưa kiểm chứng được số liệu trong câu trả lời này. Hãy đối chiếu với nguồn."
)
TOLERANCE = Decimal("0.005")
_CITATION_MARKER_RE = re.compile(r"\[\d+\]")
_LIST_PREFIX_RE = re.compile(r"(?<![\d.,])\d{1,2}[.)](?=\s)")
_NUMBER_RE = re.compile(r"[-+]?\d(?:[\d.,]*\d)?")
_PYTHON_NUMBER_RE = re.compile(r"(?<![\w.])[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")
_NEGATIVE_WORDS = ("lỗ", "giảm", "thiếu", "âm")
_SCALE_WORDS = {
    "nghìn": Decimal("1000"),
    "ngàn": Decimal("1000"),
    "triệu": Decimal("1000000"),
    "tỷ": Decimal("1000000000"),
    "tỉ": Decimal("1000000000"),
}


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


def _parse_answer_token(token: str) -> Decimal | None:
    text = token.strip()
    if not text:
        return None
    sign = Decimal("-1") if text.startswith("-") else Decimal("1")
    if text[0] in "+-":
        text = text[1:]
    if not text:
        return None
    try:
        if "," in text and "." in text:
            if text.rfind(",") > text.rfind("."):
                value = Decimal(text.replace(".", "").replace(",", "."))
            else:
                value = Decimal(text.replace(",", ""))
        elif "," in text:
            groups = text.split(",")
            if (
                1 <= len(groups[0]) <= 3
                and not groups[0].startswith("0")
                and all(len(group) == 3 and group.isdigit() for group in groups[1:])
            ):
                value = Decimal("".join(groups))
            else:
                value = Decimal(text.replace(",", "."))
        elif "." in text:
            groups = text.split(".")
            if (
                1 <= len(groups[0]) <= 3
                and not groups[0].startswith("0")
                and all(len(group) == 3 and group.isdigit() for group in groups[1:])
            ):
                value = Decimal("".join(groups))
            else:
                value = Decimal(text)
        else:
            value = Decimal(text)
    except InvalidOperation:
        return None
    return sign * value


def _answer_candidates(
    answer: str,
) -> list[list[tuple[Decimal, bool, bool, str]]]:
    cleaned = _CITATION_MARKER_RE.sub(lambda match: " " * len(match.group(0)), answer)
    cleaned = _LIST_PREFIX_RE.sub(lambda match: " " * len(match.group(0)), cleaned)
    groups: list[list[tuple[Decimal, bool, bool, str]]] = []
    for match in _NUMBER_RE.finditer(cleaned):
        token = match.group(0)
        base = _parse_answer_token(token)
        if base is None:
            continue
        tail = cleaned[match.end() : match.end() + 24].casefold()
        prefix = cleaned[max(0, match.start() - 30) : match.start()].casefold()
        percent = bool(re.match(r"\s*%", tail))
        scale = Decimal("1")
        used_scale = percent
        for word, multiplier in _SCALE_WORDS.items():
            if re.match(rf"\s*{re.escape(word)}", tail):
                scale = multiplier
                used_scale = True
                break
        negative = base < 0 or bool(re.search(rf"(?:{'|'.join(_NEGATIVE_WORDS)})\s*$", prefix))
        value = abs(base) * scale
        if negative:
            value = -value
        tolerance = used_scale
        if percent:
            groups.append(
                [
                    (value, tolerance, True, token),
                    (value / Decimal("100"), tolerance, True, token),
                ]
            )
        else:
            groups.append([(value, tolerance, used_scale, token)])
    return groups


def _parse_python_numbers(outputs: Sequence[str]) -> list[tuple[Decimal, bool, bool, str]]:
    values: list[tuple[Decimal, bool, bool, str]] = []
    for output in outputs:
        for match in _PYTHON_NUMBER_RE.finditer(output):
            token = match.group(0)
            try:
                value = Decimal(token)
            except InvalidOperation:
                continue
            has_decimal = value != value.to_integral_value()
            values.append((value, has_decimal, False, token))
            if output[match.end() : match.end() + 2].lstrip().startswith("%"):
                values.append((value / Decimal("100"), True, True, token))
    return values


def _citation_values(
    citations: Sequence[UUID],
    seen_chunks: Mapping[UUID, RetrievedChunk],
) -> list[tuple[Decimal, bool, bool, str]]:
    values: list[tuple[Decimal, bool, bool, str]] = []
    for chunk_id in citations:
        chunk = seen_chunks.get(chunk_id)
        if chunk is None:
            continue
        text = chunk.text
        for match in _NUMBER_RE.finditer(text):
            token = match.group(0)
            base = _parse_answer_token(token)
            if base is None:
                continue
            tail = text[match.end() : match.end() + 24].casefold()
            percent = bool(re.match(r"\s*%", tail))
            scale = Decimal("1")
            for word, multiplier in _SCALE_WORDS.items():
                if re.match(rf"\s*{re.escape(word)}", tail):
                    scale = multiplier
                    break
            value = base * scale
            has_decimal = value != value.to_integral_value()
            values.append((value, has_decimal, bool(scale != 1 or percent), token))
            if percent:
                values.append(
                    (value / Decimal("100"), True, True, token),
                )
        metadata = " ".join(
            part
            for part in (
                chunk.file_name or "",
                chunk.section or "",
                str(chunk.page_number) if chunk.page_number is not None else "",
            )
            if part
        )
        for match in _NUMBER_RE.finditer(metadata):
            parsed_value = _parse_answer_token(match.group(0))
            if parsed_value is not None:
                values.append(
                    (
                        parsed_value,
                        parsed_value != parsed_value.to_integral_value(),
                        False,
                        match.group(0),
                    )
                )
    return values


def _question_values(question: str) -> list[tuple[Decimal, bool, bool, str]]:
    values: list[tuple[Decimal, bool, bool, str]] = []
    for match in _NUMBER_RE.finditer(question):
        value = _parse_answer_token(match.group(0))
        if value is not None:
            values.append((value, value != value.to_integral_value(), False, match.group(0)))
    return values


def _matches(
    candidate: tuple[Decimal, bool, bool, str],
    evidence: Sequence[tuple[Decimal, bool, bool, str]],
) -> bool:
    value, answer_tolerance, _, _ = candidate
    for evidence_value, evidence_decimal, _, _ in evidence:
        if value == evidence_value:
            return True
        if (
            (answer_tolerance or evidence_decimal)
            and evidence_value != 0
            and abs(value - evidence_value) <= abs(evidence_value) * TOLERANCE
        ):
            return True
    return False


def verify_answer(
    *,
    answer: str,
    citations: Sequence[UUID],
    artifacts: Sequence[UUID],
    seen_chunks: Mapping[UUID, RetrievedChunk],
    run_python_outputs: Sequence[str],
    run_python_run_ids: Sequence[UUID],
    question: str = "",
    extra_errors: Sequence[str] = (),
    today: date | None = None,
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
            "Mã artifact không đến từ run_python thành công của lượt chạy này: "
            + ", ".join(unknown_artifacts)
        )

    if stripped == REFUSAL_ANSWER:
        if citations or artifacts:
            errors.append("Câu trả lời từ chối không được kèm trích dẫn hoặc mã artifact.")
        return VerifierResult(passed=not errors, errors=errors)

    if not citations and not artifacts:
        errors.append("Câu trả lời cần trích dẫn tài liệu hoặc kết quả tính toán từ run_python.")

    answer_candidates = _answer_candidates(stripped)
    evidence = [
        *_citation_values(citations, seen_chunks),
        *_question_values(question),
        *_parse_python_numbers(run_python_outputs),
    ]
    if today is not None:
        evidence.extend(_question_values(today.strftime("%d/%m/%Y")))
    for group in answer_candidates:
        if not any(_matches(candidate, evidence) for candidate in group):
            token = group[0][3]
            errors.append(
                f"Số '{token}' không xuất hiện trong trích dẫn hoặc kết quả "
                "run_python của lượt chạy này."
            )

    return VerifierResult(passed=not errors, errors=errors)
