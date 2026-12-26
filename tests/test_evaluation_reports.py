from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.evaluation_reports import (
    load_evaluation_runs,
    summarize_evaluation_runs,
)


def _report(
    *,
    generated_at: str,
    commit: str,
    accuracy: float,
    citation: float,
    stability: float,
    tokens: float,
    latency: float,
) -> dict[str, Any]:
    return {
        "generated_at": generated_at,
        "commit": commit,
        "provider": "opencode-go",
        "split": "dev",
        "question_count": 45,
        "runs_per_question": 3,
        "metrics": {
            "accuracy": accuracy,
            "citation_correctness": citation,
            "refusal_accuracy": 1.0,
            "stability": stability,
            "average_tokens_per_question": tokens,
            "median_latency_seconds": latency,
            "total_tokens": 1000,
            "total_cost_usd": 0.0,
            "question_count": 45,
            "run_count": 135,
        },
    }


def _write_report(directory: Path, name: str, payload: Any) -> None:
    target = directory / name / "report.json"
    target.parent.mkdir(parents=True)
    if isinstance(payload, str):
        target.write_text(payload, encoding="utf-8")
    else:
        target.write_text(json.dumps(payload), encoding="utf-8")


def test_load_evaluation_runs_parses_sorts_and_skips_bad_reports(
    tmp_path: Path,
) -> None:
    reports = tmp_path / "reports"
    _write_report(
        reports,
        "older",
        _report(
            generated_at="2026-12-20T10:00:00Z",
            commit="aaa111",
            accuracy=0.9,
            citation=0.95,
            stability=0.8,
            tokens=15000.0,
            latency=12.0,
        ),
    )
    _write_report(
        reports,
        "newer",
        _report(
            generated_at="2026-12-22T10:00:00Z",
            commit="bbb222",
            accuracy=1.0,
            citation=1.0,
            stability=1.0,
            tokens=16000.0,
            latency=9.5,
        ),
    )
    _write_report(reports, "broken", "{not json")
    _write_report(reports, "missing-metrics", {"generated_at": "2026-12-22T10:00:00Z"})

    runs = load_evaluation_runs(reports)

    assert [run.run_id for run in runs] == ["newer", "older"]
    newest = runs[0]
    assert newest.commit == "bbb222"
    assert newest.provider == "opencode-go"
    assert newest.split == "dev"
    assert newest.questions == 45
    assert newest.runs_per_question == 3
    assert newest.accuracy == 1.0
    assert newest.citation_correctness == 1.0
    assert newest.stability == 1.0
    assert newest.average_tokens_per_question == 16000.0
    assert newest.median_latency_seconds == 9.5
    assert newest.total_tokens == 1000
    assert newest.total_cost_usd == 0.0


def test_load_evaluation_runs_missing_directory_is_empty(tmp_path: Path) -> None:
    assert load_evaluation_runs(tmp_path / "does-not-exist") == []
    assert summarize_evaluation_runs([]) is None


def test_summarize_evaluation_runs_averages_metrics(tmp_path: Path) -> None:
    reports = tmp_path / "reports"
    _write_report(
        reports,
        "one",
        _report(
            generated_at="2026-12-20T10:00:00Z",
            commit="aaa111",
            accuracy=0.8,
            citation=0.9,
            stability=0.7,
            tokens=10000.0,
            latency=10.0,
        ),
    )
    _write_report(
        reports,
        "two",
        _report(
            generated_at="2026-12-21T10:00:00Z",
            commit="bbb222",
            accuracy=1.0,
            citation=1.0,
            stability=0.9,
            tokens=20000.0,
            latency=20.0,
        ),
    )
    runs = load_evaluation_runs(reports)
    averages = summarize_evaluation_runs(runs)

    assert averages is not None
    assert averages.run_count == 2
    assert averages.accuracy == 0.9
    assert averages.citation_correctness == 0.95
    assert averages.refusal_accuracy == 1.0
    assert averages.stability == 0.8
    assert averages.average_tokens_per_question == 15000.0
    assert averages.median_latency_seconds == 15.0


def test_summarize_evaluation_runs_ignores_fake_provider(tmp_path: Path) -> None:
    reports = tmp_path / "reports"
    _write_report(
        reports,
        "real",
        _report(
            generated_at="2026-12-20T10:00:00Z",
            commit="aaa111",
            accuracy=1.0,
            citation=1.0,
            stability=1.0,
            tokens=10000.0,
            latency=10.0,
        ),
    )
    fake = _report(
        generated_at="2026-12-21T10:00:00Z",
        commit="bbb222",
        accuracy=0.0,
        citation=0.0,
        stability=0.0,
        tokens=99999.0,
        latency=99.0,
    )
    fake["provider"] = "fake"
    _write_report(reports, "fake-run", fake)
    runs = load_evaluation_runs(reports)
    averages = summarize_evaluation_runs(runs)

    assert [run.run_id for run in runs] == ["fake-run", "real"]
    assert averages is not None
    assert averages.run_count == 1
    assert averages.accuracy == 1.0
    assert averages.citation_correctness == 1.0
    assert averages.average_tokens_per_question == 10000.0
    assert averages.median_latency_seconds == 10.0
    fake_only = [run for run in runs if run.provider == "fake"]
    assert summarize_evaluation_runs(fake_only) is None
