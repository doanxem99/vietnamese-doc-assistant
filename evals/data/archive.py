from __future__ import annotations

import re
import zipfile
from pathlib import Path

FIXED_W3CDTF = "2026-01-05T08:00:00Z"


def _normalize_core_xml(data: bytes) -> bytes:
    text = data.decode("utf-8")
    text = re.sub(
        r"(<dcterms:(?:created|modified)\b[^>]*>)[^<]*(</dcterms:(?:created|modified)>)",
        rf"\g<1>{FIXED_W3CDTF}\g<2>",
        text,
    )
    return text.encode("utf-8")


def normalize_office_zip(path: Path) -> None:
    """Rewrite an Office ZIP archive with fixed timestamps for reproducibility."""
    with zipfile.ZipFile(path, "r") as source:
        entries = [(info, source.read(info.filename)) for info in source.infolist()]
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as target:
        for info, data in entries:
            fixed_info = zipfile.ZipInfo(info.filename, date_time=(1980, 1, 1, 0, 0, 0))
            fixed_info.compress_type = zipfile.ZIP_DEFLATED
            fixed_info.external_attr = info.external_attr
            if info.filename == "docProps/core.xml":
                data = _normalize_core_xml(data)
            target.writestr(fixed_info, data)
