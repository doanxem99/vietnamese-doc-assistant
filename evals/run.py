from __future__ import annotations

import argparse
import subprocess
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import psycopg
from psycopg.rows import dict_row

from core.agent.loop import Agent, AgentRunResult
from core.agent.prompts import build_workspace_summary
from core.agent.routing import route_llm
from core.agent.tools import WorkspaceToolkit
from core.ingestion.ocr import create_default_ocr_engine
from core.ingestion.pipeline import process_ingestion_job
from core.llm import OpenCodeGoClient, OpenCodeGoConfig
from core.queue import IngestionJob
from core.repository import (
    create_file,
    create_workspace,
    get_workspace,
    list_files,
    list_workspaces,
)
from core.retrieval.hybrid import RetrievedChunk, get_chunk
from core.sandbox.runner import SandboxRunner
from core.storage import FileStorage
from evals.load_sample import SAMPLE_WORKSPACE_NAME, ensure_sample_data
from evals.metrics import (
    EvalReport,
    EvalTargets,
    QuestionRunResult,
    compute_metrics,
    evaluate_targets,
    grade_answer,
    render_markdown,
)
from evals.questions.schema import Question, load_questions

DEFAULT_QUESTION_PATH = Path(__file__).resolve().parent / "questions" / "questions.jsonl"
DEFAULT_REPORT_DIR = Path(__file__).resolve().parent / "reports"
DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data" / "generated"
QuestionRunner = Callable[[Question], AgentRunResult]
CitationLookup = Callable[[UUID], RetrievedChunk | None]


def detect_commit() -> str:
    result = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )
    commit = result.stdout.strip()
    return commit if result.returncode == 0 and commit else "unknown"


class EvalRunner:
    def __init__(
        self,
        question_runner: QuestionRunner,
        citation_lookup: CitationLookup,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._question_runner = question_runner
        self._citation_lookup = citation_lookup
        self._clock = clock

    def run(
        self,
        questions: Sequence[Question],
        *,
        runs: int = 3,
        provider: str,
        split: str,
        commit: str | None = None,
        generated_at: datetime | None = None,
    ) -> EvalReport:
        results: list[QuestionRunResult] = []
        for question in questions:
            for run_index in range(runs):
                started_at = self._clock()
                answer = ""
                citations: list[UUID] = []
                verifier_passed = False
                total_tokens = 0
                cost_usd: float | None = None
                error: str | None = None
                try:
                    agent_result = self._question_runner(question)
                    answer = agent_result.answer
                    citations = agent_result.citations
                    verifier_passed = agent_result.verifier_passed
                    total_tokens = agent_result.total_tokens
                    cost_usd = agent_result.cost_usd
                except Exception as exc:
                    error = f"{type(exc).__name__}: {exc}"
                duration = max(0.0, self._clock() - started_at)
                correct = error is None and grade_answer(
                    question.type,
                    question.expected_answer,
                    answer,
                )

                citation_correct = 0
                citation_total = 0
                if question.source_file is not None:
                    if citations:
                        citation_total = len(citations)
                        for chunk_id in citations:
                            chunk = self._citation_lookup(chunk_id)
                            if (
                                chunk is not None
                                and chunk.file_name == question.source_file
                                and (
                                    question.source_page is None
                                    or chunk.page_number == question.source_page
                                )
                            ):
                                citation_correct += 1
                    else:
                        citation_total = 1

                results.append(
                    QuestionRunResult(
                        question_id=question.id,
                        question_type=question.type,
                        split=question.split,
                        run_index=run_index,
                        expected_answer=question.expected_answer,
                        answer=answer,
                        correct=correct,
                        citations=[str(chunk_id) for chunk_id in citations],
                        citation_correct_count=citation_correct,
                        citation_total=citation_total,
                        verifier_passed=verifier_passed,
                        total_tokens=total_tokens,
                        cost_usd=cost_usd,
                        duration_seconds=duration,
                        error=error,
                    )
                )

        metrics = compute_metrics(results)
        targets = EvalTargets()
        target_results, missed_targets = evaluate_targets(metrics, targets)
        return EvalReport(
            generated_at=generated_at or datetime.now(UTC),
            commit=commit or detect_commit(),
            provider=provider,
            split=split,
            runs_per_question=runs,
            question_count=len(questions),
            metrics=metrics,
            targets=targets,
            target_results=target_results,
            missed_targets=missed_targets,
            results=results,
        )


class FakeQuestionRunner:
    def __init__(self) -> None:
        self._chunks: dict[UUID, RetrievedChunk] = {}

    def __call__(self, question: Question) -> AgentRunResult:
        citations: list[UUID] = []
        artifacts: list[UUID] = []
        if question.type in {"document_lookup", "mixed"} and question.source_file is not None:
            chunk_id = uuid5(NAMESPACE_URL, f"fake-chunk:{question.id}")
            citations.append(chunk_id)
            self._chunks[chunk_id] = RetrievedChunk(
                chunk_id=chunk_id,
                file_id=uuid5(NAMESPACE_URL, f"fake-file:{question.source_file}"),
                file_name=question.source_file,
                page_number=question.source_page or 1,
                section=None,
                text=question.expected_answer,
                score=1.0,
            )
        if question.type in {"calculation", "mixed"}:
            artifacts.append(uuid5(NAMESPACE_URL, f"fake-run:{question.id}"))
        return AgentRunResult(
            run_id=uuid4(),
            answer=question.expected_answer,
            citations=citations,
            artifacts=artifacts,
            verifier_passed=True,
            verifier_errors=[],
            limit_reached=False,
            refusal=question.type == "unanswerable",
            steps=[],
            total_tokens=100,
            cost_usd=0.0,
            total_seconds=0.01,
            model_calls=1,
        )

    def citation_lookup(self, chunk_id: UUID) -> RetrievedChunk | None:
        return self._chunks.get(chunk_id)


def write_report(report: EvalReport, output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "report.json"
    markdown_path = output_dir / "report.md"
    json_path.write_text(
        report.model_dump_json(indent=2),
        encoding="utf-8",
    )
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, markdown_path


def _build_real_runner(
    *,
    workspace_id: UUID | None,
    data_dir: Path,
) -> tuple[QuestionRunner, CitationLookup, UUID]:
    from apps.api.config import Settings

    settings = Settings.from_env()
    provider = OpenCodeGoClient(OpenCodeGoConfig.from_env())
    sandbox_runner = SandboxRunner(
        upload_dir=settings.upload_dir,
        artifact_root=settings.artifact_root,
        image=settings.sandbox_image,
    )
    storage = FileStorage(settings.upload_dir)
    ocr_engine = create_default_ocr_engine()
    files = ensure_sample_data(data_dir)

    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        from core.db import run_migrations

        run_migrations(conn)
        if workspace_id is not None:
            workspace = get_workspace(conn, workspace_id)
            if workspace is None:
                raise RuntimeError(f"Workspace not found: {workspace_id}")
        else:
            existing = [
                workspace
                for workspace in list_workspaces(conn)
                if workspace.name == SAMPLE_WORKSPACE_NAME
            ]
            if existing:
                workspace = existing[0]
            else:
                workspace = create_workspace(conn, SAMPLE_WORKSPACE_NAME)
                conn.commit()

        existing_files = {
            file_record.original_name: file_record for file_record in list_files(conn, workspace.id)
        }
        for path in files:
            existing_file = existing_files.get(path.name)
            if existing_file is not None and existing_file.status == "ready":
                continue
            if existing_file is None:
                file_id = uuid4()
                content = path.read_bytes()
                storage_path = storage.save(
                    workspace_id=workspace.id,
                    file_id=file_id,
                    extension=path.suffix,
                    content=content,
                )
                file_record = create_file(
                    conn,
                    file_id=file_id,
                    workspace_id=workspace.id,
                    original_name=path.name,
                    file_type=path.suffix.lstrip("."),
                    size_bytes=len(content),
                    storage_path=storage_path,
                )
                conn.commit()
            else:
                file_record = existing_file
            outcome = process_ingestion_job(
                conn,
                job=IngestionJob(file_id=file_record.id, workspace_id=workspace.id),
                storage=storage,
                embedder=provider,
                ocr_engine=ocr_engine,
            )
            conn.commit()
            if outcome.status != "ready":
                raise RuntimeError(f"Ingestion failed for {path.name}: {outcome.error}")

    def question_runner(question: Question) -> AgentRunResult:
        with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
            toolkit = WorkspaceToolkit(
                conn=conn,
                workspace_id=workspace.id,
                embedder=provider,
                sandbox_runner=sandbox_runner,
            )
            routed_llm, routing_decision = route_llm(provider, question.question)
            agent = Agent(
                llm=routed_llm,
                toolkit=toolkit,
                conn=conn,
                workspace_id=workspace.id,
                workspace_summary=build_workspace_summary(conn, workspace.id),
                routing_decision=routing_decision,
            )
            return agent.run(question.question)

    def citation_lookup(chunk_id: UUID) -> RetrievedChunk | None:
        with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
            return get_chunk(conn, workspace_id=workspace.id, chunk_id=chunk_id)

    return question_runner, citation_lookup, workspace.id


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the evaluation set")
    parser.add_argument("--provider", choices=["fake", "opencode"], default="fake")
    parser.add_argument("--split", choices=["dev", "test", "all"], default="test")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--write-results-doc", type=Path, default=None)
    parser.add_argument("--workspace-id", type=UUID, default=None)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    args = parser.parse_args(argv)
    output_dir = args.output_dir
    if output_dir is None:
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        output_dir = DEFAULT_REPORT_DIR / f"{args.provider}-{args.split}-{timestamp}"

    questions = load_questions(DEFAULT_QUESTION_PATH)
    if args.split != "all":
        questions = [question for question in questions if question.split == args.split]
    if args.limit is not None:
        questions = questions[: args.limit]

    if args.provider == "fake":
        fake = FakeQuestionRunner()
        runner = EvalRunner(fake, fake.citation_lookup)
        report = runner.run(
            questions,
            runs=args.runs,
            provider="fake",
            split=args.split,
        )
    else:
        question_runner, citation_lookup, workspace_id = _build_real_runner(
            workspace_id=args.workspace_id,
            data_dir=args.data_dir,
        )
        print(f"Using workspace: {workspace_id}")
        runner = EvalRunner(question_runner, citation_lookup)
        report = runner.run(
            questions,
            runs=args.runs,
            provider="opencode-go",
            split=args.split,
        )

    json_path, markdown_path = write_report(report, output_dir)
    markdown = render_markdown(report)
    if args.write_results_doc is not None:
        args.write_results_doc.parent.mkdir(parents=True, exist_ok=True)
        args.write_results_doc.write_text(markdown, encoding="utf-8")
    print(f"Report: {json_path} and {markdown_path}")
    print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
