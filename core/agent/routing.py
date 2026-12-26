from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal, Protocol, cast

from pydantic import BaseModel, ConfigDict, Field

from core.llm import ChatMessage, ChatResponse, LLMClient, ToolDefinition

HARD_SCORE_THRESHOLD = 2
LONG_QUESTION_TOKEN_THRESHOLD = 18
HARD_KEYWORDS = (
    "tính",
    "tổng",
    "chiết khấu",
    "giảm giá",
    "chênh lệch",
    "so sánh",
    "cao nhất",
    "thấp nhất",
    "trung bình",
    "tỷ lệ",
    "tỉ lệ",
    "phần trăm",
    "quý",
    "doanh thu",
    "số lượng",
    "thành tiền",
    "áp dụng",
    "nếu",
    "tối đa",
    "tối thiểu",
    "bao nhiêu tiền",
    "cộng",
    "trừ",
    "nhân với",
    "chia cho",
    "nhiều nhất",
    "ít nhất",
    "biểu đồ",
    "xếp hạng",
)
MATH_SYMBOL_RE = re.compile(r"[%+=*]|(?<!\d)/(?!\d)")
TOKEN_RE = re.compile(r"\w+", re.UNICODE)


class RoutingDecision(BaseModel):
    model_config = ConfigDict(frozen=True)

    difficulty: Literal["easy", "hard"]
    model: str
    reason: str
    score: int
    signals: list[str] = Field(default_factory=list)


class ModelSelectableLLM(Protocol):
    def chat(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolDefinition] | None = None,
        *,
        temperature: float = 0.0,
        session_id: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
    ) -> ChatResponse: ...


class PinnedModelLLM:
    def __init__(self, client: ModelSelectableLLM, model: str) -> None:
        self._client = client
        self._model = model

    def chat(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolDefinition] | None = None,
        *,
        temperature: float = 0.0,
        session_id: str | None = None,
        timeout_seconds: float | None = None,
    ) -> ChatResponse:
        return self._client.chat(
            messages,
            tools,
            temperature=temperature,
            session_id=session_id,
            model=self._model,
            timeout_seconds=timeout_seconds,
        )


def _has_keyword(text: str, keyword: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(keyword)}(?!\w)", text) is not None


def route_question(
    question: str,
    *,
    previous_question: str | None = None,
    strong_model: str,
    cheap_model: str,
) -> RoutingDecision:
    combined = " ".join(
        part for part in ((previous_question or "").casefold(), question.casefold()) if part
    )
    normalized = " ".join(combined.split())
    current = " ".join(question.casefold().split())
    tokens = TOKEN_RE.findall(normalized)
    score = 0
    signals: list[str] = []
    for keyword in HARD_KEYWORDS:
        if _has_keyword(normalized, keyword):
            score += 2
            signals.append(f"keyword:{keyword}")
    if MATH_SYMBOL_RE.search(normalized):
        score += 2
        signals.append("math_symbol")
    if len(tokens) > LONG_QUESTION_TOKEN_THRESHOLD:
        score += 1
        signals.append("long_question")
    if current.count("?") > 1:
        score += 1
        signals.append("multiple_questions")
    hard = score >= HARD_SCORE_THRESHOLD
    model = strong_model if hard else cheap_model
    reason = f"complex signals: {', '.join(signals)}" if signals else "short simple lookup"
    return RoutingDecision(
        difficulty="hard" if hard else "easy",
        model=model,
        reason=reason,
        score=score,
        signals=signals,
    )


def route_llm(
    llm: LLMClient,
    question: str,
    *,
    previous_question: str | None = None,
) -> tuple[LLMClient, RoutingDecision | None]:
    strong_model = getattr(llm, "chat_model", None)
    cheap_model = getattr(llm, "cheap_model", None)
    if not isinstance(strong_model, str) or not isinstance(cheap_model, str):
        return llm, None
    decision = route_question(
        question,
        previous_question=previous_question,
        strong_model=strong_model,
        cheap_model=cheap_model,
    )
    pinned = PinnedModelLLM(cast(ModelSelectableLLM, llm), decision.model)
    return cast(LLMClient, pinned), decision
