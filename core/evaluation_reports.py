from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict


class EvaluationRunSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: str
    generated_at: datetime
    commit: str
    provider: str
    split: str
    questions: int
    runs_per_question: int
    accuracy: float
    citation_correctness: float
    refusal_accuracy: float
    stability: float
    average_tokens_per_question: float
    median_latency_seconds: float
    total_tokens: int
    total_cost_usd: float | None = None


class EvaluationAverages(BaseModel):
    model_config = ConfigDict(frozen=True)

    accuracy: float
    citation_correctness: float
    refusal_accuracy: float
    stability: float
    average_tokens_per_question: float
    median_latency_seconds: float
    run_count: int


def _parse_report(path: Path) -> EvaluationRunSummary | None:
    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    metrics = data.get("metrics")
    if not isinstance(metrics, dict):
        return None
    total_cost = metrics.get("total_cost_usd")
    try:
        return EvaluationRunSummary(
            run_id=path.parent.name,
            generated_at=data["generated_at"],
            commit=str(data["commit"]),
            provider=str(data.get("provider", "unknown")),
            split=str(data.get("split", "unknown")),
            questions=int(data["question_count"]),
            runs_per_question=int(data["runs_per_question"]),
            accuracy=float(metrics["accuracy"]),
            citation_correctness=float(metrics["citation_correctness"]),
            refusal_accuracy=float(metrics["refusal_accuracy"]),
            stability=float(metrics["stability"]),
            average_tokens_per_question=float(metrics["average_tokens_per_question"]),
            median_latency_seconds=float(metrics["median_latency_seconds"]),
            total_tokens=int(metrics.get("total_tokens", 0)),
            total_cost_usd=float(total_cost) if isinstance(total_cost, (int, float)) else None,
        )
    except (KeyError, TypeError, ValueError):
        return None


def load_evaluation_runs(directory: Path) -> list[EvaluationRunSummary]:
    if not directory.is_dir():
        return []
    runs: list[EvaluationRunSummary] = []
    for report_path in sorted(directory.glob("*/report.json")):
        summary = _parse_report(report_path)
        if summary is not None:
            runs.append(summary)
    runs.sort(key=lambda run: (run.generated_at, run.run_id), reverse=True)
    return runs


def summarize_evaluation_runs(
    runs: Sequence[EvaluationRunSummary],
) -> EvaluationAverages | None:
    real_runs = [run for run in runs if run.provider.casefold() != "fake"]
    if not real_runs:
        return None
    count = len(real_runs)
    return EvaluationAverages(
        accuracy=sum(run.accuracy for run in real_runs) / count,
        citation_correctness=sum(run.citation_correctness for run in real_runs) / count,
        refusal_accuracy=sum(run.refusal_accuracy for run in real_runs) / count,
        stability=sum(run.stability for run in real_runs) / count,
        average_tokens_per_question=(
            sum(run.average_tokens_per_question for run in real_runs) / count
        ),
        median_latency_seconds=sum(run.median_latency_seconds for run in real_runs) / count,
        run_count=count,
    )
