from __future__ import annotations

import shutil
from pathlib import Path
from uuid import UUID

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".xlsx": "xlsx",
    ".csv": "csv",
}


class FileStorage:
    def __init__(self, root: Path) -> None:
        self._root = root

    @property
    def root(self) -> Path:
        return self._root

    def save(
        self,
        *,
        workspace_id: UUID,
        file_id: UUID,
        extension: str,
        content: bytes,
    ) -> str:
        if extension not in ALLOWED_EXTENSIONS:
            raise ValueError("Unsupported file extension")
        relative_path = Path(str(workspace_id)) / f"{file_id}{extension}"
        target = self.resolve(relative_path.as_posix())
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return relative_path.as_posix()

    def resolve(self, relative_path: str) -> Path:
        root = self._root.resolve()
        target = (root / relative_path).resolve()
        if target != root and root not in target.parents:
            raise ValueError("Invalid storage path")
        return target

    def delete_workspace(self, workspace_id: UUID) -> None:
        root = self._root.resolve()
        target = (root / str(workspace_id)).resolve()
        if target == root or root not in target.parents:
            raise ValueError("Invalid storage path")
        if target.exists():
            shutil.rmtree(target)

    def delete_relative(self, relative_path: str) -> None:
        root = self._root.resolve()
        target = self.resolve(relative_path)
        if target == root or target.is_dir():
            raise ValueError("Invalid file path")
        if target.is_symlink() or target.is_file():
            target.unlink()
        parent = target.parent
        while parent != root and root in parent.parents:
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent
