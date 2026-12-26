from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from core.agent.verifier import REFUSAL_ANSWER
from evals.metrics import EvalReport
from evals.questions.schema import Question
from evals.run import EvalRunner, FakeQuestionRunner, main, write_report


def _question(
    question_id: str,
    question_type: str,
    *,
    expected_answer: str,
    source_file: str | None = None,
    source_page: int | None = None,
    reference_calculation: str | None = None,
) -> Question:
    return Question(
        id=question_id,
        type=question_type,  # type: ignore[arg-type]
        question=f"Câu hỏi {question_id}",
        expected_answer=expected_answer,
        source_file=source_file,
        source_page=source_page,
        reference_calculation=reference_calculation,
        split="test",
    )


def test_fake_runner_scores_full_metrics_and_writes_reports(tmp_path: Path) -> None:
    questions = [
        _question(
            "q001",
            "document_lookup",
            expected_answer="30 ngày",
            source_file="contract.pdf",
            source_page=3,
        ),
        _question(
            "q002",
            "calculation",
            expected_answer="3.136.217.000 đồng",
            reference_calculation="SUM(...)",
        ),
        _question(
            "q003",
            "mixed",
            expected_answer="1.234.567 đồng; Giám đốc phê duyệt",
            source_file="internal_policy.pdf",
            source_page=2,
            reference_calculation="SUM(...)",
        ),
        _question("q004", "unanswerable", expected_answer=REFUSAL_ANSWER),
    ]
    fake = FakeQuestionRunner()
    runner = EvalRunner(fake, fake.citation_lookup)

    report = runner.run(
        questions,
        runs=3,
        provider="fake",
        split="test",
        commit="testcommit",
        generated_at=datetime(2026, 12, 17, 12, 0, tzinfo=UTC),
    )

    assert report.metrics.accuracy == 1.0
    assert report.metrics.citation_correctness == 1.0
    assert report.metrics.refusal_accuracy == 1.0
    assert report.metrics.stability == 1.0
    assert report.metrics.average_tokens_per_question == 100.0
    assert report.metrics.question_count == 4
    assert report.metrics.run_count == 12
    assert report.missed_targets == []
    assert all(report.target_results.values())
    assert len(report.results) == 12

    json_path, markdown_path = write_report(report, tmp_path)
    assert json_path.is_file()
    assert markdown_path.is_file()
    loaded = EvalReport.model_validate_json(json_path.read_text(encoding="utf-8"))
    assert loaded.metrics.accuracy == 1.0
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "testcommit" in markdown
    assert "2026-12-17" in markdown


def test_three_run_aggregation_marks_unstable_question() -> None:
    question = _question(
        "q001",
        "document_lookup",
        expected_answer="30 ngày",
        source_file="contract.pdf",
        source_page=3,
    )
    calls = 0
    fake = FakeQuestionRunner()

    def runner_call(item: Question) -> object:
        nonlocal calls
        calls += 1
        result = fake(item)
        if calls == 3:
            return result.model_copy(update={"answer": "45 ngày"})
        return result

    runner = EvalRunner(runner_call, fake.citation_lookup)  # type: ignore[arg-type]
    report = runner.run(
        [question],
        runs=3,
        provider="fake",
        split="test",
        commit="testcommit",
        generated_at=datetime(2026, 12, 17, 12, 0, tzinfo=UTC),
    )

    assert report.metrics.accuracy == pytest.approx(2 / 3)
    assert report.metrics.stability == 0.0
    assert report.metrics.citation_correctness == 1.0


def test_cli_default_output_dir_creates_timestamped_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import evals.run as run_module

    monkeypatch.setattr(run_module, "DEFAULT_REPORT_DIR", tmp_path)
    exit_code = main(
        [
            "--provider",
            "fake",
            "--limit",
            "2",
            "--runs",
            "1",
        ]
    )

    assert exit_code == 0
    reports = list(tmp_path.glob("*/report.json"))
    assert len(reports) == 1
    assert reports[0].parent.name.startswith("fake-test-")
    assert reports[0].parent.parent == tmp_path


def test_cli_fake_smoke_runs_ten_questions_without_db_or_api_key(tmp_path: Path) -> None:
    exit_code = main(
        [
            "--provider",
            "fake",
            "--limit",
            "10",
            "--runs",
            "1",
            "--output-dir",
            str(tmp_path),
        ]
    )

    assert exit_code == 0
    reports = list(tmp_path.glob("report.json"))
    assert len(reports) == 1
    data = json.loads(reports[0].read_text(encoding="utf-8"))
    assert data["metrics"]["run_count"] == 10
    assert data["metrics"]["accuracy"] == 1.0
    assert data["provider"] == "fake"
    assert data["question_count"] == 10
