from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date
from uuid import UUID

from core.agent.verifier import VerifierResult, extract_numbers, verify_answer
from core.retrieval.hybrid import RetrievedChunk

_CITATION_MARKER_RE = re.compile(r"\[(\d+)\]")
_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
_STOPWORDS = {
    "và",
    "là",
    "của",
    "cho",
    "có",
    "không",
    "theo",
    "với",
    "tại",
    "trong",
    "trên",
    "từ",
    "đến",
    "này",
    "đó",
    "khi",
    "nếu",
    "hoặc",
    "thì",
    "mà",
    "để",
    "bằng",
    "về",
    "ra",
    "vào",
    "lại",
    "cũng",
    "đã",
    "đang",
    "sẽ",
    "cần",
    "phải",
    "ai",
    "gì",
    "nào",
    "bao",
    "nhiêu",
    "một",
    "các",
    "những",
    "được",
}


def _content_words(text: str) -> set[str]:
    return {
        word
        for word in _WORD_RE.findall(text.casefold())
        if len(word) >= 2 and word not in _STOPWORDS
    }


def _shares_evidence(answer: str, chunk_text: str) -> bool:
    answer_without_markers = _CITATION_MARKER_RE.sub(" ", answer)
    if extract_numbers(answer_without_markers) & extract_numbers(chunk_text):
        return True
    return bool(_content_words(answer_without_markers) & _content_words(chunk_text))


def prune_citations(
    answer: str,
    citations: Sequence[UUID],
    seen_chunks: Mapping[UUID, RetrievedChunk],
) -> tuple[str, list[UUID]]:
    citation_list = list(citations)
    if not citation_list or not answer.strip():
        return answer, citation_list

    keep_flags: list[bool] = []
    for citation_id in citation_list:
        chunk = seen_chunks.get(citation_id)
        if chunk is None:
            keep_flags.append(True)
        else:
            keep_flags.append(_shares_evidence(answer, chunk.text))

    if not any(keep_flags):
        keep_flags[0] = True
    kept_indices = [index for index, keep in enumerate(keep_flags) if keep]
    if len(kept_indices) == len(citation_list):
        return answer, citation_list

    marker_mapping = {
        old_index + 1: new_index + 1 for new_index, old_index in enumerate(kept_indices)
    }

    def rewrite_marker(match: re.Match[str]) -> str:
        marker = int(match.group(1))
        if marker < 1 or marker > len(citation_list):
            return match.group(0)
        new_marker = marker_mapping.get(marker)
        return f"[{new_marker}]" if new_marker is not None else ""

    rewritten = _CITATION_MARKER_RE.sub(rewrite_marker, answer)
    if rewritten != answer:
        rewritten = re.sub(r"[ \t]{2,}", " ", rewritten).strip()
    return rewritten, [citation_list[index] for index in kept_indices]


def self_check_answer(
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
    base = verify_answer(
        answer=answer,
        citations=citations,
        artifacts=artifacts,
        seen_chunks=seen_chunks,
        run_python_outputs=run_python_outputs,
        run_python_run_ids=run_python_run_ids,
        question=question,
        extra_errors=extra_errors,
        today=today,
    )
    errors = list(base.errors)
    for match in _CITATION_MARKER_RE.finditer(answer):
        marker = int(match.group(1))
        if marker < 1 or marker > len(citations):
            errors.append(
                f"Câu trả lời nhắc tới trích dẫn [{marker}] nhưng không có "
                "trong danh sách citations."
            )
    return VerifierResult(passed=not errors, errors=errors)
