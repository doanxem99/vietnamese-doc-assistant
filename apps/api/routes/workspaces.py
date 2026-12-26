from __future__ import annotations

import json
import logging
import mimetypes
import shutil
import unicodedata
from collections.abc import AsyncGenerator, Callable, Generator
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote
from uuid import UUID, uuid4

import psycopg
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, Response, StreamingResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, field_validator
from starlette.concurrency import iterate_in_threadpool

from apps.api.config import Settings
from apps.api.dependencies import (
    get_current_user,
    get_db,
    get_embedder,
    get_llm,
    get_queue,
    get_rate_limiter,
    get_sandbox_runner,
    get_settings,
    get_storage,
)
from apps.api.limits import (
    DAILY_QUESTION_LIMIT_MESSAGE,
    RUNNING_TOTAL_LIMIT_MESSAGE,
    RUNNING_USER_LIMIT_MESSAGE,
)
from core.agent.loop import (
    MAX_HISTORY_MESSAGES,
    Agent,
    AgentRunResult,
    build_history_messages,
)
from core.agent.prompts import build_workspace_summary
from core.agent.routing import route_llm
from core.agent.tools import WorkspaceToolkit
from core.auth import AUTH_REQUIRED_MESSAGE, SESSION_COOKIE_NAME, hash_session_token
from core.export import (
    ExportChart,
    ExportMessage,
    render_conversation_docx,
    render_conversation_pdf,
    render_table_xlsx,
)
from core.ingestion.pipeline import apply_spreadsheet_cleaning
from core.models import (
    Conversation,
    ConversationDetail,
    FeedbackRecord,
    FileRecord,
    UserRecord,
    Workspace,
)
from core.queue import JobQueue
from core.repository import (
    add_message,
    create_conversation,
    create_file,
    delete_conversation_record,
    delete_file_record,
    delete_workspace_for_user,
    find_file_by_name,
    get_conversation,
    get_file,
    get_run_log,
    get_user_by_session_hash,
    get_workspace_for_user,
    list_conversations,
    list_files,
    list_messages,
    list_recent_messages,
    list_workspaces_for_user,
    reset_failed_file_for_retry,
    set_file_status,
    upsert_feedback,
)
from core.repository import create_workspace as insert_workspace
from core.retrieval.hybrid import MAX_PASSAGE_CHARS, get_chunk
from core.retrieval.tools import list_files as list_file_info
from core.storage import ALLOWED_EXTENSIONS, FileStorage

router = APIRouter(prefix="/workspaces", tags=["workspaces"])
logger = logging.getLogger(__name__)

CurrentUser = Annotated[UserRecord, Depends(get_current_user)]


def _require_workspace(
    db: psycopg.Connection[Any],
    workspace_id: UUID,
    user_id: UUID,
) -> Workspace:
    workspace = get_workspace_for_user(db, workspace_id, user_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail=WORKSPACE_NOT_FOUND)
    return workspace


MAX_UPLOAD_ERROR = "Tệp vượt quá giới hạn 20 MB"
MAX_QUESTION_CHARS = 4000
QUESTION_TOO_LONG_MESSAGE = "Câu hỏi không được vượt quá 4000 ký tự."
INVALID_TYPE_ERROR = "Định dạng tệp không được hỗ trợ"
INVALID_CONTENT_ERROR = "Nội dung tệp không hợp lệ hoặc không khớp định dạng"
EMPTY_FILE_ERROR = "Tệp rỗng"
WORKSPACE_NOT_FOUND = "Không tìm thấy không gian làm việc"
FILE_NOT_FOUND = "Không tìm thấy tệp"
QUEUE_ERROR = "Không thể xếp hàng xử lý tệp"
CONVERSATION_NOT_FOUND = "Không tìm thấy cuộc trò chuyện"
CONVERSATION_BUSY = "Cuộc trò chuyện này đang trả lời câu hỏi khác."
QUESTION_FAILURE_MESSAGE = "Không thể xử lý câu hỏi. Vui lòng thử lại."
DEFAULT_CONVERSATION_TITLE = "Cuộc trò chuyện"
EXPORT_NOT_READY_ERROR = "Chỉ có thể xuất tệp bảng tính đã sẵn sàng"
EXPORT_FAILED_ERROR = "Không thể xuất bảng tính"
DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _attachment_response(content: bytes, media_type: str, filename: str) -> Response:
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _read_export_artifact(
    settings: Settings,
    workspace_id: UUID,
    run_id: str,
    relative_path: str,
) -> bytes | None:
    try:
        run_uuid = UUID(run_id)
    except ValueError:
        return None
    base = (settings.artifact_root / str(workspace_id) / str(run_uuid)).resolve()
    raw = base / relative_path
    if raw.is_symlink():
        return None
    target = raw.resolve()
    if base not in target.parents or not target.is_file():
        return None
    try:
        return target.read_bytes()
    except OSError:
        return None


def _export_messages(
    db: psycopg.Connection[Any],
    settings: Settings,
    workspace_id: UUID,
    conversation_id: UUID,
) -> list[ExportMessage]:
    export_messages: list[ExportMessage] = []
    for message in list_messages(
        db,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
    ):
        charts: list[ExportChart] = []
        for artifact in message.artifacts:
            if not isinstance(artifact, dict):
                continue
            run_id = artifact.get("run_id")
            files = artifact.get("files")
            if not isinstance(run_id, str) or not isinstance(files, list):
                continue
            for file_info in files:
                if not isinstance(file_info, dict):
                    continue
                media_type = file_info.get("media_type")
                if not isinstance(media_type, str) or not media_type.startswith("image/"):
                    continue
                name = file_info.get("name") or file_info.get("path") or "chart.png"
                relative_path = file_info.get("name") or file_info.get("path")
                if not isinstance(name, str) or not isinstance(relative_path, str):
                    continue
                content = _read_export_artifact(
                    settings,
                    workspace_id,
                    run_id,
                    relative_path,
                )
                if content is not None:
                    charts.append(ExportChart(name=name, content=content))
        export_messages.append(
            ExportMessage(
                role=message.role,
                content=message.content,
                citations=list(message.citations),
                charts=charts,
                verifier_passed=message.verifier_passed,
                limit_reached=message.limit_reached,
            )
        )
    return export_messages


def _conversation_title(question: str) -> str:
    normalized = " ".join(question.split())
    return normalized[:80].rstrip() or DEFAULT_CONVERSATION_TITLE


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Tên không gian làm việc không được để trống")
        return stripped


class AskRequest(BaseModel):
    question: str = Field(min_length=1)
    conversation_id: UUID | None = None

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Câu hỏi không được để trống")
        if len(stripped) > MAX_QUESTION_CHARS:
            raise ValueError(QUESTION_TOO_LONG_MESSAGE)
        return stripped


class FeedbackRequest(BaseModel):
    rating: Literal[-1, 1]
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("note")
    @classmethod
    def strip_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


def _sse(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _stream_events_with_close(
    events: Generator[str, None, None],
    close: Callable[[], None],
) -> AsyncGenerator[str, None]:
    try:
        async for chunk in iterate_in_threadpool(events):
            yield chunk
    finally:
        try:
            events.close()
        finally:
            close()


def _chunk_answer(answer: str, size: int = 160) -> list[str]:
    if not answer:
        return [""]
    return [answer[index : index + size] for index in range(0, len(answer), size)]


def _artifact_payloads(
    result: AgentRunResult,
    workspace_id: UUID,
) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    for artifact_run_id in result.artifacts:
        code = ""
        stdout = ""
        stderr = ""
        files: list[dict[str, Any]] = []
        for step in result.steps:
            if step.tool_name != "run_python":
                continue
            try:
                parsed = json.loads(step.result)
            except (TypeError, ValueError):
                continue
            if not isinstance(parsed, dict) or parsed.get("run_id") != str(artifact_run_id):
                continue
            raw_code = step.arguments.get("code")
            code = raw_code if isinstance(raw_code, str) else ""
            stdout = str(parsed.get("stdout", ""))
            stderr = str(parsed.get("stderr", ""))
            raw_files = parsed.get("artifacts", [])
            if isinstance(raw_files, list):
                for item in raw_files:
                    if not isinstance(item, dict):
                        continue
                    name = item.get("name")
                    if not isinstance(name, str) or not name:
                        continue
                    files.append(
                        {
                            "name": name,
                            "path": str(item.get("path", name)),
                            "media_type": str(item.get("media_type", "application/octet-stream")),
                            "size_bytes": int(item.get("size_bytes", 0)),
                            "url": (
                                f"/workspaces/{workspace_id}/artifacts/{artifact_run_id}/"
                                f"{quote(name, safe='/')}"
                            ),
                        }
                    )
            break
        payloads.append(
            {
                "run_id": str(artifact_run_id),
                "code": code,
                "stdout": stdout,
                "stderr": stderr,
                "files": files,
            }
        )
    return payloads


def _validate_signature(extension: str, content: bytes) -> None:
    if extension == ".pdf" and not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail=INVALID_CONTENT_ERROR)
    if extension in {".docx", ".xlsx"} and not content.startswith(b"PK\x03\x04"):
        raise HTTPException(status_code=400, detail=INVALID_CONTENT_ERROR)
    if extension == ".csv" and b"\x00" in content:
        raise HTTPException(status_code=400, detail=INVALID_CONTENT_ERROR)


def _read_upload(file: UploadFile, max_bytes: int) -> bytes:
    chunks = bytearray()
    while True:
        chunk = file.file.read(1024 * 1024)
        if not chunk:
            break
        chunks.extend(chunk)
        if len(chunks) > max_bytes:
            raise HTTPException(status_code=413, detail=MAX_UPLOAD_ERROR)
    if not chunks:
        raise HTTPException(status_code=400, detail=EMPTY_FILE_ERROR)
    return bytes(chunks)


@router.get("", response_model=list[Workspace])
def list_workspaces_endpoint(
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
) -> list[Workspace]:
    return list_workspaces_for_user(db, current_user.id)


@router.post("", response_model=Workspace, status_code=status.HTTP_201_CREATED)
def create_workspace_endpoint(
    payload: WorkspaceCreate,
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
) -> Workspace:
    workspace = insert_workspace(db, payload.name, owner_user_id=current_user.id)
    db.commit()
    return workspace


@router.post(
    "/{workspace_id}/files",
    response_model=FileRecord,
    status_code=status.HTTP_201_CREATED,
)
def upload_file_endpoint(
    workspace_id: UUID,
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
    storage: Annotated[FileStorage, Depends(get_storage)],
    queue: Annotated[JobQueue, Depends(get_queue)],
    settings: Annotated[Settings, Depends(get_settings)],
    file: Annotated[UploadFile, File(...)],
    replace: Annotated[bool, Form()] = False,
) -> FileRecord:
    _require_workspace(db, workspace_id, current_user.id)

    original_name = unicodedata.normalize("NFC", Path(file.filename or "").name)
    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=INVALID_TYPE_ERROR)

    existing = find_file_by_name(db, workspace_id=workspace_id, original_name=original_name)
    if existing is not None and not replace:
        raise HTTPException(
            status_code=409,
            detail="Tệp cùng tên đã tồn tại. Thay bằng bản mới?",
        )

    content = _read_upload(file, settings.max_upload_bytes)
    _validate_signature(extension, content)

    file_id = uuid4()
    storage_path = storage.save(
        workspace_id=workspace_id,
        file_id=file_id,
        extension=extension,
        content=content,
    )
    record = create_file(
        db,
        file_id=file_id,
        workspace_id=workspace_id,
        original_name=original_name,
        file_type=ALLOWED_EXTENSIONS[extension],
        size_bytes=len(content),
        storage_path=storage_path,
    )
    db.commit()

    try:
        queue.enqueue(file_id=record.id, workspace_id=workspace_id)
    except Exception as exc:
        set_file_status(
            db,
            workspace_id=workspace_id,
            file_id=record.id,
            status="failed",
            error_message=QUEUE_ERROR,
        )
        db.commit()
        raise HTTPException(status_code=503, detail=QUEUE_ERROR) from exc

    if existing is not None:
        old_paths = _file_asset_paths(existing)
        delete_file_record(db, workspace_id=workspace_id, file_id=existing.id)
        db.commit()
        for relative_path in old_paths:
            try:
                storage.delete_relative(relative_path)
            except (OSError, ValueError):
                logger.exception("Failed to remove replaced file asset %s", relative_path)

    return record


def _file_asset_paths(record: FileRecord) -> list[str]:
    paths = [record.storage_path]
    profile = record.profile if isinstance(record.profile, dict) else None
    raw_sheets = profile.get("sheets") if profile is not None else None
    if isinstance(raw_sheets, list):
        for sheet in raw_sheets:
            if not isinstance(sheet, dict):
                continue
            for key in ("clean_csv_path", "table_csv_path"):
                raw_path = sheet.get(key)
                if isinstance(raw_path, str) and raw_path and raw_path not in paths:
                    paths.append(raw_path)
    return paths


@router.get("/{workspace_id}/files", response_model=list[FileRecord])
def list_files_endpoint(
    workspace_id: UUID,
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
) -> list[FileRecord]:
    _require_workspace(db, workspace_id, current_user.id)
    return list_files(db, workspace_id)


@router.get("/{workspace_id}/files/{file_id}", response_model=FileRecord)
def get_file_endpoint(
    workspace_id: UUID,
    file_id: UUID,
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
) -> FileRecord:
    _require_workspace(db, workspace_id, current_user.id)
    record = get_file(db, workspace_id=workspace_id, file_id=file_id)
    if record is None:
        raise HTTPException(status_code=404, detail=FILE_NOT_FOUND)
    return record


@router.get("/{workspace_id}/files/{file_id}/export.xlsx")
def export_table_endpoint(
    workspace_id: UUID,
    file_id: UUID,
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    _require_workspace(db, workspace_id, current_user.id)
    record = get_file(db, workspace_id=workspace_id, file_id=file_id)
    if record is None:
        raise HTTPException(status_code=404, detail=FILE_NOT_FOUND)
    if record.status != "ready" or record.file_type not in {"xlsx", "csv"}:
        raise HTTPException(status_code=400, detail=EXPORT_NOT_READY_ERROR)
    try:
        path = FileStorage(settings.upload_dir).resolve(record.storage_path)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=FILE_NOT_FOUND) from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail=FILE_NOT_FOUND)
    try:
        export_path = path
        export_sheets: list[tuple[str, Path]] | None = None
        profile = record.profile if isinstance(record.profile, dict) else None
        raw_sheets = profile.get("sheets") if profile is not None else None
        if isinstance(raw_sheets, list) and raw_sheets:
            clean_sheets: list[tuple[str, Path]] = []
            for index, sheet in enumerate(raw_sheets):
                if not isinstance(sheet, dict):
                    clean_sheets = []
                    break
                clean_csv_path = sheet.get("clean_csv_path")
                if not isinstance(clean_csv_path, str) or not clean_csv_path:
                    clean_sheets = []
                    break
                try:
                    clean_sheets.append(
                        (
                            str(sheet.get("name", f"Sheet{index + 1}")),
                            FileStorage(settings.upload_dir).resolve(clean_csv_path),
                        )
                    )
                except ValueError:
                    clean_sheets = []
                    break
            if clean_sheets and all(sheet_path.is_file() for _, sheet_path in clean_sheets):
                if record.file_type == "csv":
                    export_path = clean_sheets[0][1]
                else:
                    export_sheets = clean_sheets
        content = render_table_xlsx(
            export_path,
            record.file_type,
            Path(record.original_name).stem or "Du_lieu",
            sheets=export_sheets,
        )
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=EXPORT_FAILED_ERROR) from exc
    return _attachment_response(
        content,
        XLSX_MEDIA_TYPE,
        f"bang-tinh-{file_id}.xlsx",
    )


@router.post("/{workspace_id}/files/{file_id}/clean", response_model=FileRecord)
def clean_file_endpoint(
    workspace_id: UUID,
    file_id: UUID,
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
    storage: Annotated[FileStorage, Depends(get_storage)],
) -> FileRecord:
    _require_workspace(db, workspace_id, current_user.id)
    record = get_file(db, workspace_id=workspace_id, file_id=file_id)
    if record is None:
        raise HTTPException(status_code=404, detail=FILE_NOT_FOUND)
    if record.status != "ready" or record.file_type not in {"xlsx", "csv"}:
        raise HTTPException(
            status_code=409,
            detail="Chỉ có thể làm sạch tệp bảng tính đã sẵn sàng",
        )
    try:
        apply_spreadsheet_cleaning(db, file_record=record, storage=storage)
    except (ValueError, OSError) as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail="Không thể làm sạch tệp") from exc
    db.commit()
    updated = get_file(db, workspace_id=workspace_id, file_id=file_id)
    if updated is None:
        raise HTTPException(status_code=404, detail=FILE_NOT_FOUND)
    return updated


@router.post("/{workspace_id}/files/{file_id}/retry", response_model=FileRecord)
def retry_file_endpoint(
    workspace_id: UUID,
    file_id: UUID,
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
    queue: Annotated[JobQueue, Depends(get_queue)],
) -> FileRecord:
    _require_workspace(db, workspace_id, current_user.id)
    record = get_file(db, workspace_id=workspace_id, file_id=file_id)
    if record is None:
        raise HTTPException(status_code=404, detail=FILE_NOT_FOUND)
    if record.status != "failed":
        raise HTTPException(status_code=409, detail="Chỉ có thể thử lại tệp bị lỗi")
    if not record.retryable:
        raise HTTPException(status_code=409, detail="Không thể thử lại tệp này.")

    updated = reset_failed_file_for_retry(
        db,
        workspace_id=workspace_id,
        file_id=file_id,
    )
    if updated is None:
        raise HTTPException(status_code=409, detail="Chỉ có thể thử lại tệp bị lỗi")
    db.commit()

    try:
        queue.enqueue(file_id=updated.id, workspace_id=workspace_id)
    except Exception as exc:
        set_file_status(
            db,
            workspace_id=workspace_id,
            file_id=updated.id,
            status="failed",
            error_message=QUEUE_ERROR,
        )
        db.commit()
        raise HTTPException(status_code=503, detail=QUEUE_ERROR) from exc

    return updated


@router.post("/{workspace_id}/runs/{run_id}/feedback", response_model=FeedbackRecord)
def submit_feedback_endpoint(
    workspace_id: UUID,
    run_id: UUID,
    payload: FeedbackRequest,
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
) -> FeedbackRecord:
    _require_workspace(db, workspace_id, current_user.id)
    if get_run_log(db, workspace_id=workspace_id, run_id=run_id) is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy câu trả lời")
    record = upsert_feedback(
        db,
        workspace_id=workspace_id,
        run_id=run_id,
        rating=payload.rating,
        note=payload.note,
    )
    db.commit()
    return record


@router.get("/{workspace_id}/conversations", response_model=list[Conversation])
def list_conversations_endpoint(
    workspace_id: UUID,
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
) -> list[Conversation]:
    _require_workspace(db, workspace_id, current_user.id)
    return list_conversations(db, workspace_id)


@router.get("/{workspace_id}/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation_endpoint(
    workspace_id: UUID,
    conversation_id: UUID,
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
) -> ConversationDetail:
    _require_workspace(db, workspace_id, current_user.id)
    conversation = get_conversation(
        db,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND)
    messages = list_messages(db, workspace_id=workspace_id, conversation_id=conversation_id)
    return ConversationDetail(**conversation.model_dump(), messages=messages)


@router.get("/{workspace_id}/conversations/{conversation_id}/export/{format}")
def export_conversation_endpoint(
    workspace_id: UUID,
    conversation_id: UUID,
    format: Literal["docx", "pdf"],
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    _require_workspace(db, workspace_id, current_user.id)
    conversation = get_conversation(
        db,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND)
    messages = _export_messages(db, settings, workspace_id, conversation_id)
    if format == "docx":
        content = render_conversation_docx(
            conversation.title,
            conversation.created_at,
            messages,
        )
        media_type = DOCX_MEDIA_TYPE
    else:
        content = render_conversation_pdf(
            conversation.title,
            conversation.created_at,
            messages,
        )
        media_type = "application/pdf"
    return _attachment_response(
        content,
        media_type,
        f"hoi-thoai-{str(conversation_id)[:8]}.{format}",
    )


def _short_auth_user(settings: Settings, request: Request) -> UserRecord:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail=AUTH_REQUIRED_MESSAGE)
    with psycopg.connect(settings.database_url, row_factory=dict_row) as auth_conn:
        user = get_user_by_session_hash(auth_conn, hash_session_token(token))
    if user is None:
        raise HTTPException(status_code=401, detail=AUTH_REQUIRED_MESSAGE)
    return user


@router.post("/{workspace_id}/questions")
def ask_question_endpoint(
    workspace_id: UUID,
    payload: AskRequest,
    request: Request,
) -> StreamingResponse:
    settings: Settings = request.app.state.settings
    limiter = get_rate_limiter(request)
    cached_user: Any = getattr(request.state, "current_user", None)
    if isinstance(cached_user, UserRecord):
        user = cached_user
    else:
        user = _short_auth_user(settings, request)

    with psycopg.connect(settings.database_url, row_factory=dict_row) as setup_conn:
        if get_workspace_for_user(setup_conn, workspace_id, user.id) is None:
            raise HTTPException(status_code=404, detail=WORKSPACE_NOT_FOUND)
        if (
            payload.conversation_id is not None
            and get_conversation(
                setup_conn,
                workspace_id=workspace_id,
                conversation_id=payload.conversation_id,
            )
            is None
        ):
            raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND)

    limiter_state, slot_token = limiter.acquire_running(user.id)
    if limiter_state == "user_limit":
        raise HTTPException(status_code=429, detail=RUNNING_USER_LIMIT_MESSAGE)
    if limiter_state == "global_limit":
        raise HTTPException(status_code=429, detail=RUNNING_TOTAL_LIMIT_MESSAGE)
    slot_released = False

    def release_slot() -> None:
        nonlocal slot_released
        if not slot_released:
            slot_released = True
            limiter.release_running(user.id, slot_token)

    try:
        run_conn = psycopg.connect(settings.database_url, row_factory=dict_row)
    except Exception:
        release_slot()
        raise
    try:
        conversation_id: UUID
        if payload.conversation_id is None:
            conversation = create_conversation(
                run_conn,
                workspace_id=workspace_id,
                title=_conversation_title(payload.question),
            )
            conversation_id = conversation.id
        else:
            existing_conversation = get_conversation(
                run_conn,
                workspace_id=workspace_id,
                conversation_id=payload.conversation_id,
            )
            if existing_conversation is None:
                raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND)
            conversation_id = existing_conversation.id
        lock_row = run_conn.execute(
            "SELECT pg_try_advisory_lock(hashtext('question_run'), hashtext(%s)) AS locked",
            (str(conversation_id),),
        ).fetchone()
        if lock_row is None or not lock_row["locked"]:
            raise HTTPException(status_code=409, detail=CONVERSATION_BUSY)
        run_conn.commit()
        if not limiter.consume_daily_question(user.id, limit=settings.question_daily_limit):
            raise HTTPException(status_code=429, detail=DAILY_QUESTION_LIMIT_MESSAGE)
        llm = get_llm(request)
        embedder = get_embedder(request)
        sandbox_runner = get_sandbox_runner(request)
    except Exception:
        run_conn.rollback()
        run_conn.close()
        release_slot()
        raise
    question = payload.question

    def event_stream() -> Generator[str, None, None]:
        user_message_saved = False
        assistant_message_saved = False
        try:
            yield _sse("conversation", {"conversation_id": str(conversation_id)})
            recent_messages = (
                list_recent_messages(
                    run_conn,
                    workspace_id=workspace_id,
                    conversation_id=conversation_id,
                    limit=MAX_HISTORY_MESSAGES,
                )
                if payload.conversation_id is not None
                else []
            )
            history = build_history_messages(recent_messages)
            previous_question = next(
                (message.content for message in reversed(history) if message.role == "user"),
                None,
            )
            add_message(
                run_conn,
                conversation_id=conversation_id,
                workspace_id=workspace_id,
                role="user",
                content=question,
                citations=[],
                artifacts=[],
            )
            run_conn.commit()
            user_message_saved = True

            toolkit = WorkspaceToolkit(
                conn=run_conn,
                workspace_id=workspace_id,
                embedder=embedder,
                sandbox_runner=sandbox_runner,
            )
            routed_llm, routing_decision = route_llm(
                llm,
                question,
                previous_question=previous_question,
            )
            agent = Agent(
                llm=routed_llm,
                toolkit=toolkit,
                conn=run_conn,
                workspace_id=workspace_id,
                conversation_id=conversation_id,
                workspace_summary=build_workspace_summary(run_conn, workspace_id),
                history=history,
                routing_decision=routing_decision,
            )
            result: AgentRunResult | None = None
            for event in agent.stream(question):
                if isinstance(event, str):
                    yield _sse("status", {"message": event})
                else:
                    result = event
            if result is None:
                raise RuntimeError("Agent stream ended without a result")
            answer = result.answer
            if result.refusal:
                not_ready = [
                    info
                    for info in list_file_info(run_conn, workspace_id)
                    if info.status != "ready"
                ]
                if not_ready:
                    names = ", ".join(f"{info.name} ({info.status})" for info in not_ready)
                    answer = f"{answer}\n\nTệp chưa sẵn sàng: {names}."
            citations: list[dict[str, Any]] = []
            for citation_id in result.citations:
                chunk = get_chunk(
                    run_conn,
                    workspace_id=workspace_id,
                    chunk_id=citation_id,
                )
                if chunk is None:
                    citations.append(
                        {
                            "chunk_id": str(citation_id),
                            "file_id": None,
                            "file_name": None,
                            "file_type": None,
                            "page_number": None,
                            "section": None,
                            "text": None,
                        }
                    )
                else:
                    citations.append(
                        {
                            "chunk_id": str(chunk.chunk_id),
                            "file_id": str(chunk.file_id),
                            "file_name": chunk.file_name,
                            "file_type": chunk.file_type,
                            "page_number": chunk.page_number,
                            "section": chunk.section,
                            "text": chunk.text[:MAX_PASSAGE_CHARS],
                        }
                    )
            artifact_payloads = _artifact_payloads(result, workspace_id)
            add_message(
                run_conn,
                conversation_id=conversation_id,
                workspace_id=workspace_id,
                role="assistant",
                content=answer,
                citations=citations,
                artifacts=artifact_payloads,
                run_id=result.run_id,
            )
            run_conn.commit()
            assistant_message_saved = True
            for piece in _chunk_answer(answer):
                yield _sse("answer_delta", {"text": piece})

            yield _sse("citations", {"citations": citations})
            yield _sse("artifacts", {"artifacts": artifact_payloads})
            yield _sse(
                "done",
                {
                    "run_id": str(result.run_id),
                    "conversation_id": str(conversation_id),
                    "answer": answer,
                    "verifier_passed": result.verifier_passed,
                    "verifier_errors": result.verifier_errors,
                    "limit_reached": result.limit_reached,
                    "refusal": result.refusal,
                    "total_tokens": result.total_tokens,
                    "cost_usd": result.cost_usd,
                    "total_seconds": result.total_seconds,
                    "model": result.routing_decision.model
                    if result.routing_decision is not None
                    else None,
                    "routing_decision": result.routing_decision.model_dump(mode="json")
                    if result.routing_decision is not None
                    else None,
                },
            )
        except Exception:
            logger.exception("Question stream failed for workspace %s", workspace_id)
            if user_message_saved and not assistant_message_saved:
                try:
                    run_conn.rollback()
                    add_message(
                        run_conn,
                        conversation_id=conversation_id,
                        workspace_id=workspace_id,
                        role="assistant",
                        content=QUESTION_FAILURE_MESSAGE,
                        citations=[],
                        artifacts=[],
                    )
                    run_conn.commit()
                except Exception:
                    run_conn.rollback()
                    logger.exception(
                        "Failed to save question failure message for workspace %s",
                        workspace_id,
                    )
            yield _sse(
                "error",
                {
                    "message": QUESTION_FAILURE_MESSAGE,
                    "conversation_id": str(conversation_id),
                },
            )
        finally:
            close_run_connection()

    def close_run_connection() -> None:
        release_slot()
        if not getattr(run_conn, "closed", False):
            run_conn.close()

    return StreamingResponse(
        _stream_events_with_close(event_stream(), close_run_connection),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workspace_endpoint(
    workspace_id: UUID,
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    if get_workspace_for_user(db, workspace_id, current_user.id) is None:
        raise HTTPException(status_code=404, detail=WORKSPACE_NOT_FOUND)
    deleted = delete_workspace_for_user(
        db,
        workspace_id=workspace_id,
        user_id=current_user.id,
    )
    if not deleted:
        raise HTTPException(status_code=404, detail=WORKSPACE_NOT_FOUND)
    try:
        FileStorage(settings.upload_dir).delete_workspace(workspace_id)
        FileStorage(settings.artifact_root).delete_workspace(workspace_id)
    except (OSError, ValueError) as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Không thể xóa không gian làm việc.",
        ) from exc
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{workspace_id}/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_file_endpoint(
    workspace_id: UUID,
    file_id: UUID,
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
    storage: Annotated[FileStorage, Depends(get_storage)],
) -> Response:
    _require_workspace(db, workspace_id, current_user.id)
    record = get_file(db, workspace_id=workspace_id, file_id=file_id)
    if record is None:
        raise HTTPException(status_code=404, detail=FILE_NOT_FOUND)
    asset_paths = _file_asset_paths(record)
    delete_file_record(db, workspace_id=workspace_id, file_id=file_id)
    db.commit()
    for relative_path in asset_paths:
        try:
            storage.delete_relative(relative_path)
        except (OSError, ValueError):
            logger.exception("Failed to remove file asset %s", relative_path)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/{workspace_id}/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_conversation_endpoint(
    workspace_id: UUID,
    conversation_id: UUID,
    current_user: CurrentUser,
    db: Annotated[psycopg.Connection[Any], Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    _require_workspace(db, workspace_id, current_user.id)
    conversation = get_conversation(
        db,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND)
    run_ids = delete_conversation_record(
        db,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
    )
    if run_ids is None:
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND)
    db.commit()
    artifact_root = settings.artifact_root.resolve()
    for run_id in run_ids:
        target = (artifact_root / str(workspace_id) / str(run_id)).resolve()
        if artifact_root in target.parents and target.exists() and not target.is_symlink():
            shutil.rmtree(target, ignore_errors=True)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{workspace_id}/artifacts/{run_id}/{file_path:path}")
def get_artifact_endpoint(
    workspace_id: UUID,
    run_id: UUID,
    file_path: str,
    request: Request,
    current_user: CurrentUser,
) -> FileResponse:
    settings: Settings = request.app.state.settings
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        if get_workspace_for_user(conn, workspace_id, current_user.id) is None:
            raise HTTPException(status_code=404, detail=WORKSPACE_NOT_FOUND)
    base = (settings.artifact_root / str(workspace_id) / str(run_id)).resolve()
    raw_target = base / file_path
    if raw_target.is_symlink():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp đầu ra")
    target = raw_target.resolve()
    if base not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp đầu ra")
    media_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    if media_type.startswith("image/"):
        return FileResponse(target, media_type=media_type)
    return FileResponse(target, media_type=media_type, filename=target.name)
