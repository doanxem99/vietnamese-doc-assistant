from __future__ import annotations

import argparse
import os
import time
from pathlib import Path
from typing import Any

import httpx2
from pydantic import BaseModel, ConfigDict

from evals.data.generate_documents import generate_documents
from evals.data.generate_spreadsheets import generate_spreadsheets

SAMPLE_WORKSPACE_NAME = "Sample workspace (synthetic)"
DEFAULT_GENERATED_DIR = Path(__file__).resolve().parent / "data" / "generated"
DEFAULT_SAMPLE_EMAIL = "sample@example.local"
DEFAULT_SAMPLE_PASSWORD = "sample-password-2026"
EXPECTED_FILES = (
    "customer_contract_an_nhien.pdf",
    "customer_contract_binh_minh.pdf",
    "customer_contract_hong_phuc.pdf",
    "supplier_contract_viet_xanh.docx",
    "price_list_2026.pdf",
    "internal_policy.pdf",
    "invoice_HD-2026-001.pdf",
    "invoice_HD-2026-002.pdf",
    "invoice_HD-2026-003.pdf",
    "invoice_HD-2026-004.pdf",
    "invoice_HD-2026-005.pdf",
    "sales_2026.xlsx",
    "expenses_2026.csv",
    "inventory.xlsx",
)
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
}


class LoadResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    workspace_id: str
    created_workspace: bool
    uploaded_files: int
    skipped_files: int
    ready_files: int
    failed_files: list[str]


def ensure_sample_data(output_dir: Path) -> list[Path]:
    if not all((output_dir / name).is_file() for name in EXPECTED_FILES):
        output_dir.mkdir(parents=True, exist_ok=True)
        generate_documents(output_dir)
        generate_spreadsheets(output_dir)
    return [output_dir / name for name in EXPECTED_FILES if (output_dir / name).is_file()]


def _response_json(response: httpx2.Response, context: str) -> Any:
    if response.status_code >= 400:
        raise RuntimeError(f"{context} failed: HTTP {response.status_code} {response.text[:200]}")
    try:
        return response.json()
    except ValueError as exc:
        raise RuntimeError(f"{context} returned invalid JSON") from exc


def ensure_sample_session(
    client: httpx2.Client,
    *,
    email: str,
    password: str,
) -> None:
    credentials = {"email": email.strip(), "password": password}
    signup = client.post("/auth/signup", json=credentials)
    if signup.status_code in {200, 201}:
        return
    if signup.status_code not in {401, 409}:
        raise RuntimeError(f"Sample signup failed: HTTP {signup.status_code} {signup.text[:200]}")
    login = client.post("/auth/login", json=credentials)
    if login.status_code != 200:
        raise RuntimeError(f"Sample login failed: HTTP {login.status_code} {login.text[:200]}")


def load_sample_workspace(
    client: httpx2.Client,
    generated_dir: Path,
    *,
    workspace_name: str = SAMPLE_WORKSPACE_NAME,
    timeout_seconds: float = 120.0,
    poll_interval: float = 1.0,
) -> LoadResult:
    files = ensure_sample_data(generated_dir)
    expected_names = [path.name for path in files]

    workspaces = _response_json(client.get("/workspaces"), "List workspaces")
    if not isinstance(workspaces, list):
        raise RuntimeError("List workspaces returned an unexpected payload")
    existing_workspace = next(
        (
            workspace
            for workspace in workspaces
            if isinstance(workspace, dict) and workspace.get("name") == workspace_name
        ),
        None,
    )
    if existing_workspace is not None:
        workspace_id = str(existing_workspace["id"])
        created_workspace = False
        existing_records = _response_json(
            client.get(f"/workspaces/{workspace_id}/files"),
            "List workspace files",
        )
        if not isinstance(existing_records, list):
            raise RuntimeError("List workspace files returned an unexpected payload")
        existing_names = {
            str(record.get("original_name"))
            for record in existing_records
            if isinstance(record, dict)
        }
    else:
        created = _response_json(
            client.post("/workspaces", json={"name": workspace_name}),
            "Create workspace",
        )
        if not isinstance(created, dict) or "id" not in created:
            raise RuntimeError("Create workspace returned an unexpected payload")
        workspace_id = str(created["id"])
        created_workspace = True
        existing_names = set()

    uploaded_files = 0
    for path in files:
        if path.name in existing_names:
            continue
        content_type = CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
        with path.open("rb") as handle:
            response = client.post(
                f"/workspaces/{workspace_id}/files",
                files={"file": (path.name, handle, content_type)},
            )
        _response_json(response, f"Upload {path.name}")
        uploaded_files += 1
    skipped_files = len(files) - uploaded_files

    deadline = time.monotonic() + timeout_seconds
    while True:
        records = _response_json(
            client.get(f"/workspaces/{workspace_id}/files"),
            "Poll workspace files",
        )
        if not isinstance(records, list):
            raise RuntimeError("Poll workspace files returned an unexpected payload")
        status_by_name = {
            str(record.get("original_name")): str(record.get("status"))
            for record in records
            if isinstance(record, dict)
        }
        failed_files = sorted(
            name for name in expected_names if status_by_name.get(name) == "failed"
        )
        if failed_files:
            raise RuntimeError("File processing failed: " + ", ".join(failed_files))
        ready_files = sum(1 for name in expected_names if status_by_name.get(name) == "ready")
        if ready_files == len(files):
            return LoadResult(
                workspace_id=workspace_id,
                created_workspace=created_workspace,
                uploaded_files=uploaded_files,
                skipped_files=skipped_files,
                ready_files=ready_files,
                failed_files=[],
            )
        if time.monotonic() >= deadline:
            raise RuntimeError(
                f"Timed out waiting for ingestion: {ready_files}/{len(files)} files ready"
            )
        if poll_interval > 0:
            time.sleep(poll_interval)


def main() -> None:
    parser = argparse.ArgumentParser(description="Load the synthetic sample workspace")
    parser.add_argument(
        "--api-base-url",
        default=os.environ.get("API_BASE_URL", "http://localhost:8000"),
    )
    parser.add_argument(
        "--email",
        default=os.environ.get("SAMPLE_USER_EMAIL", DEFAULT_SAMPLE_EMAIL),
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("SAMPLE_USER_PASSWORD", DEFAULT_SAMPLE_PASSWORD),
    )
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_GENERATED_DIR)
    parser.add_argument("--timeout-seconds", type=float, default=120.0)
    args = parser.parse_args()
    try:
        with httpx2.Client(base_url=args.api_base_url, timeout=30.0) as client:
            ensure_sample_session(client, email=args.email, password=args.password)
            result = load_sample_workspace(
                client,
                args.data_dir,
                timeout_seconds=args.timeout_seconds,
            )
    except RuntimeError as exc:
        print(f"Sample workspace load failed: {exc}")
        raise SystemExit(1) from exc
    print(f"Workspace: {result.workspace_id}")
    print(f"Created: {result.created_workspace}")
    print(f"Uploaded: {result.uploaded_files}; skipped: {result.skipped_files}")
    print(f"Ready: {result.ready_files}")


if __name__ == "__main__":
    main()
