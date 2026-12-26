from __future__ import annotations

import re
from pathlib import Path

_MAX_STEM_BYTES = 150


def _safe_component(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[\\/\x00-\x1f]+", "_", value).strip() or fallback
    encoded = cleaned.encode("utf-8")
    if len(encoded) <= _MAX_STEM_BYTES:
        return cleaned
    truncated = encoded[:_MAX_STEM_BYTES]
    while True:
        try:
            return truncated.decode("utf-8")
        except UnicodeDecodeError:
            truncated = truncated[:-1]


def table_stem(file_name: str) -> str:
    stem = Path(file_name).stem
    return _safe_component(stem, "file")


def table_sheet_component(sheet_name: str) -> str:
    return _safe_component(sheet_name, "sheet")


def table_mount_name(file_name: str, sheet_name: str) -> str:
    return f"tables/{table_stem(file_name)}_{table_sheet_component(sheet_name)}.csv"


def table_mount_path(file_name: str, sheet_name: str) -> str:
    return f"/data/{table_mount_name(file_name, sheet_name)}"
