from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from uuid import UUID

from core.agent.verifier import VerifierResult, verify_answer
from core.retrieval.hybrid import RetrievedChunk

_CITATION_MARKER_RE = re.compile(r"\[(\d+)\]")


def self_check_answer(
    *,
    answer: str,
    citations: Sequence[UUID],
    artifacts: Sequence[UUID],
    seen_chunks: Mapping[UUID, RetrievedChunk],
    run_python_outputs: Sequence[str],
    run_python_run_ids: Sequence[UUID],
    extra_errors: Sequence[str] = (),
) -> VerifierResult:
    base = verify_answer(
        answer=answer,
        citations=citations,
        artifacts=artifacts,
        seen_chunks=seen_chunks,
        run_python_outputs=run_python_outputs,
        run_python_run_ids=run_python_run_ids,
        extra_errors=extra_errors,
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
