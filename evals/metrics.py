from __future__ import annotations

import re
import statistics
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.agent.verifier import REFUSAL_ANSWER, extract_numbers

QuestionType = Literal["document_lookup", "calculation", "mixed", "unanswerable"]
_STOPWORDS = {
    "và",
    "là",
    "của",
    "cho",
    "mỗi",
    "mã",
    "sản",
    "phẩm",
    "đơn",
    "vị",
    "ngày",
    "đồng",
    "tháng",
    "năm",
    "tại",
    "kho",
    "cần",
    "ai",
    "theo",
    "hợp",
    "với",
    "khách",
    "hàng",
    "mức",
    "giảm",
    "giá",
    "thời",
    "hạn",
    "thanh",
    "toán",
    "số",
    "lượng",
    "đặt",
    "tối",
    "thiểu",
    "hiệu",
    "lực",
    "trong",
    "vòng",
    "đến",
    "từ",
    "trên",
    "có",
    "được",
    "tự",
    "phê",
    "duyệt",
}
_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


class QuestionRunResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    question_id: str
    question_type: str
    split: str
    run_index: int
    expected_answer: str
    answer: str
    correct: bool
    citations: list[str] = Field(default_factory=list)
    citation_correct_count: int = 0
    citation_total: int = 0
    verifier_passed: bool = False
    total_tokens: int = 0
    cost_usd: float | None = None
    duration_seconds: float = 0.0
    error: str | None = None


class EvalMetrics(BaseModel):
    model_config = ConfigDict(frozen=True)

    accuracy: float
    citation_correctness: float
    refusal_accuracy: float
    stability: float
    average_tokens_per_question: float
    median_latency_seconds: float
    total_tokens: int
    total_cost_usd: float | None
    question_count: int
    run_count: int


class EvalTargets(BaseModel):
    model_config = ConfigDict(frozen=True)

    accuracy: float = 0.70
    citation_correctness: float = 0.80
    refusal_accuracy: float = 0.80
    stability: float = 0.60
    max_median_latency_seconds: float = 30.0


class EvalReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    generated_at: datetime
    commit: str
    provider: str
    split: str
    runs_per_question: int
    question_count: int
    metrics: EvalMetrics
    targets: EvalTargets
    target_results: dict[str, bool]
    missed_targets: list[str]
    results: list[QuestionRunResult] = Field(default_factory=list)


def _as_decimal(token: str) -> Decimal | None:
    try:
        return Decimal(token)
    except InvalidOperation:
        return None


def _within_tolerance(expected: Decimal, actual: Decimal) -> bool:
    if expected == 0:
        return actual == 0
    return abs(actual - expected) / abs(expected) <= Decimal("0.005")


def grade_answer(question_type: str, expected_answer: str, actual_answer: str) -> bool:
    actual = actual_answer.strip()
    if question_type == "unanswerable":
        return actual == REFUSAL_ANSWER

    expected_numbers = extract_numbers(expected_answer)
    actual_numbers = extract_numbers(actual)
    if not expected_numbers:
        return expected_answer.strip().casefold() in actual.casefold()

    actual_values = [value for token in actual_numbers if (value := _as_decimal(token)) is not None]
    for expected_token in expected_numbers:
        expected_value = _as_decimal(expected_token)
        if expected_value is None:
            return False
        if not any(
            _within_tolerance(expected_value, actual_value) for actual_value in actual_values
        ):
            return False

    if ";" in expected_answer:
        actual_folded = actual.casefold()
        for segment in expected_answer.split(";")[1:]:
            keywords = [
                word
                for word in _WORD_RE.findall(segment.casefold())
                if len(word) >= 2 and word not in _STOPWORDS
            ]
            if keywords and not all(keyword in actual_folded for keyword in keywords):
                return False

    return True


def compute_metrics(results: Sequence[QuestionRunResult]) -> EvalMetrics:
    if not results:
        return EvalMetrics(
            accuracy=0.0,
            citation_correctness=0.0,
            refusal_accuracy=0.0,
            stability=0.0,
            average_tokens_per_question=0.0,
            median_latency_seconds=0.0,
            total_tokens=0,
            total_cost_usd=None,
            question_count=0,
            run_count=0,
        )

    run_count = len(results)
    accuracy = sum(1 for result in results if result.correct) / run_count
    citation_total = sum(result.citation_total for result in results)
    citation_correct = sum(result.citation_correct_count for result in results)
    citation_correctness = citation_correct / citation_total if citation_total else 0.0

    refusal_results = [result for result in results if result.question_type == "unanswerable"]
    refusal_accuracy = (
        sum(1 for result in refusal_results if result.correct) / len(refusal_results)
        if refusal_results
        else 1.0
    )

    grouped: dict[str, list[QuestionRunResult]] = defaultdict(list)
    for result in results:
        grouped[result.question_id].append(result)
    stability = (
        sum(1 for runs in grouped.values() if all(run.correct for run in runs)) / len(grouped)
        if grouped
        else 0.0
    )

    total_tokens = sum(result.total_tokens for result in results)
    costs = [result.cost_usd for result in results if result.cost_usd is not None]
    total_cost = sum(costs) if costs else None
    return EvalMetrics(
        accuracy=accuracy,
        citation_correctness=citation_correctness,
        refusal_accuracy=refusal_accuracy,
        stability=stability,
        average_tokens_per_question=total_tokens / run_count,
        median_latency_seconds=statistics.median(result.duration_seconds for result in results),
        total_tokens=total_tokens,
        total_cost_usd=total_cost,
        question_count=len(grouped),
        run_count=run_count,
    )


def evaluate_targets(
    metrics: EvalMetrics,
    targets: EvalTargets,
) -> tuple[dict[str, bool], list[str]]:
    target_results = {
        "accuracy": metrics.accuracy >= targets.accuracy,
        "citation_correctness": metrics.citation_correctness >= targets.citation_correctness,
        "refusal_accuracy": metrics.refusal_accuracy >= targets.refusal_accuracy,
        "stability": metrics.stability >= targets.stability,
        "latency": metrics.median_latency_seconds < targets.max_median_latency_seconds,
    }
    labels = {
        "accuracy": (f"accuracy {metrics.accuracy:.1%} below target {targets.accuracy:.1%}"),
        "citation_correctness": (
            f"citation_correctness {metrics.citation_correctness:.1%} below target "
            f"{targets.citation_correctness:.1%}"
        ),
        "refusal_accuracy": (
            f"refusal_accuracy {metrics.refusal_accuracy:.1%} below target "
            f"{targets.refusal_accuracy:.1%}"
        ),
        "stability": f"stability {metrics.stability:.1%} below target {targets.stability:.1%}",
        "latency": (
            f"latency {metrics.median_latency_seconds:.2f}s exceeds target "
            f"{targets.max_median_latency_seconds:.2f}s"
        ),
    }
    missed = [labels[name] for name, passed in target_results.items() if not passed]
    return target_results, missed


def _status(passed: bool) -> str:
    return "PASS" if passed else "FAIL"


def render_markdown(report: EvalReport) -> str:
    metrics = report.metrics
    targets = report.targets
    results = report.target_results
    lines = [
        "# Phase 1 Evaluation Results",
        "",
        f"- Date: {report.generated_at.date().isoformat()}",
        f"- Commit: `{report.commit}`",
        f"- Provider: `{report.provider}`",
        f"- Split: `{report.split}`",
        f"- Questions: {report.question_count}",
        f"- Runs per question: {report.runs_per_question}",
        "",
        "| Metric | Result | Phase 1 target | Status |",
        "|---|---:|---:|---|",
        f"| Accuracy | {metrics.accuracy:.1%} | {targets.accuracy:.1%} | "
        f"{_status(results['accuracy'])} |",
        f"| Citation correctness | {metrics.citation_correctness:.1%} | "
        f"{targets.citation_correctness:.1%} | {_status(results['citation_correctness'])} |",
        f"| Refusal accuracy | {metrics.refusal_accuracy:.1%} | "
        f"{targets.refusal_accuracy:.1%} | {_status(results['refusal_accuracy'])} |",
        f"| Stability | {metrics.stability:.1%} | {targets.stability:.1%} | "
        f"{_status(results['stability'])} |",
        f"| Cost | {metrics.average_tokens_per_question:.1f} tokens/question | "
        f"Record only | RECORDED |",
        f"| Latency | {metrics.median_latency_seconds:.2f}s | "
        f"Under {targets.max_median_latency_seconds:.0f}s | {_status(results['latency'])} |",
        "",
        f"Total tokens: {metrics.total_tokens}",
        f"Total cost: {metrics.total_cost_usd if metrics.total_cost_usd is not None else 'n/a'}",
        "",
        "## Missed targets",
        "",
    ]
    if report.missed_targets:
        lines.extend(f"- {item}" for item in report.missed_targets)
    else:
        lines.append("None.")
    return "\n".join(lines) + "\n"
