from __future__ import annotations

from datetime import UTC, datetime

from core.agent.verifier import REFUSAL_ANSWER
from evals.metrics import (
    EvalMetrics,
    EvalReport,
    EvalTargets,
    QuestionRunResult,
    compute_metrics,
    evaluate_targets,
    grade_answer,
    render_markdown,
)


def test_grade_answer_numbers_within_tolerance_and_text_rules() -> None:
    assert grade_answer("calculation", "3.136.217.000 đồng", "Doanh thu là 3.136.217.000 đồng.")
    assert grade_answer("calculation", "1000", "Kết quả 1004")
    assert not grade_answer("calculation", "1000", "Kết quả 1010")
    assert grade_answer("document_lookup", "6%", "Chiết khấu là 6%")
    assert not grade_answer("document_lookup", "6%", "Chiết khấu là 7%")
    assert grade_answer("unanswerable", REFUSAL_ANSWER, REFUSAL_ANSWER)
    assert not grade_answer("unanswerable", REFUSAL_ANSWER, "Có thể là 30 ngày.")
    assert grade_answer(
        "mixed",
        "1.234.567 đồng; Giám đốc phê duyệt",
        "Khoản chi là 1.234.567 đồng; cần Giám đốc phê duyệt.",
    )
    assert not grade_answer(
        "mixed",
        "1.234.567 đồng; Giám đốc phê duyệt",
        "Khoản chi là 1.234.567 đồng; Nhân viên tự phê duyệt.",
    )


def _result(
    *,
    question_id: str,
    question_type: str,
    run_index: int,
    correct: bool,
    citation_correct: int,
    citation_total: int,
    tokens: int = 100,
    duration: float = 1.0,
) -> QuestionRunResult:
    return QuestionRunResult(
        question_id=question_id,
        question_type=question_type,
        split="test",
        run_index=run_index,
        expected_answer="expected",
        answer="answer",
        correct=correct,
        citations=["chunk"] if citation_total else [],
        citation_correct_count=citation_correct,
        citation_total=citation_total,
        verifier_passed=correct,
        total_tokens=tokens,
        cost_usd=0.0,
        duration_seconds=duration,
    )


def test_compute_metrics_aggregates_accuracy_citations_refusal_stability_cost_latency() -> None:
    results = [
        _result(
            question_id="q1",
            question_type="document_lookup",
            run_index=0,
            correct=True,
            citation_correct=1,
            citation_total=1,
            duration=1.0,
        ),
        _result(
            question_id="q1",
            question_type="document_lookup",
            run_index=1,
            correct=True,
            citation_correct=1,
            citation_total=1,
            duration=2.0,
        ),
        _result(
            question_id="q1",
            question_type="document_lookup",
            run_index=2,
            correct=False,
            citation_correct=0,
            citation_total=1,
            duration=3.0,
        ),
        _result(
            question_id="q2",
            question_type="unanswerable",
            run_index=0,
            correct=True,
            citation_correct=0,
            citation_total=0,
            duration=4.0,
        ),
        _result(
            question_id="q2",
            question_type="unanswerable",
            run_index=1,
            correct=True,
            citation_correct=0,
            citation_total=0,
            duration=5.0,
        ),
        _result(
            question_id="q2",
            question_type="unanswerable",
            run_index=2,
            correct=True,
            citation_correct=0,
            citation_total=0,
            duration=6.0,
        ),
    ]

    metrics = compute_metrics(results)
    targets = EvalTargets()
    target_results, missed = evaluate_targets(metrics, targets)

    assert metrics.accuracy == 5 / 6
    assert metrics.citation_correctness == 2 / 3
    assert metrics.refusal_accuracy == 1.0
    assert metrics.stability == 0.5
    assert metrics.average_tokens_per_question == 100.0
    assert metrics.median_latency_seconds == 3.5
    assert metrics.total_tokens == 600
    assert metrics.question_count == 2
    assert metrics.run_count == 6
    assert target_results["accuracy"] is True
    assert target_results["citation_correctness"] is False
    assert target_results["stability"] is False
    assert any("citation" in item.lower() for item in missed)
    assert any("stability" in item.lower() for item in missed)


def test_render_markdown_includes_metadata_metrics_targets_and_missed() -> None:
    metrics = EvalMetrics(
        accuracy=0.8,
        citation_correctness=0.9,
        refusal_accuracy=1.0,
        stability=0.7,
        average_tokens_per_question=123.4,
        median_latency_seconds=2.5,
        total_tokens=740,
        total_cost_usd=0.01,
        question_count=6,
        run_count=6,
    )
    targets = EvalTargets()
    target_results, missed = evaluate_targets(metrics, targets)
    report = EvalReport(
        generated_at=datetime(2026, 12, 17, 12, 0, tzinfo=UTC),
        commit="abc1234",
        provider="fake",
        split="test",
        runs_per_question=3,
        question_count=6,
        metrics=metrics,
        targets=targets,
        target_results=target_results,
        missed_targets=missed,
        results=[],
    )

    markdown = render_markdown(report)

    assert "Phase 1 Evaluation Results" in markdown
    assert "abc1234" in markdown
    assert "2026-12-17" in markdown
    assert "80.0%" in markdown
    assert "90.0%" in markdown
    assert "100.0%" in markdown
    assert "70.0%" in markdown
    assert "123.4" in markdown
    assert "2.50" in markdown
    assert "fake" in markdown
    assert "Missed targets" in markdown or "Không đạt" in markdown
