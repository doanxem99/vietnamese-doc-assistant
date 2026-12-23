from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from core.storage import FileStorage


def test_delete_workspace_removes_only_target_and_is_idempotent(tmp_path: Path) -> None:
    upload_dir = tmp_path / "uploads"
    storage = FileStorage(upload_dir)
    workspace_a = uuid4()
    workspace_b = uuid4()
    storage.save(
        workspace_id=workspace_a,
        file_id=uuid4(),
        extension=".pdf",
        content=b"%PDF-1.4\n",
    )
    storage.save(
        workspace_id=workspace_b,
        file_id=uuid4(),
        extension=".pdf",
        content=b"%PDF-1.4\n",
    )

    storage.delete_workspace(workspace_a)

    assert not (upload_dir / str(workspace_a)).exists()
    assert (upload_dir / str(workspace_b)).exists()
    assert upload_dir.exists()
    storage.delete_workspace(workspace_a)
