from __future__ import annotations

import io
import shutil
from typing import Protocol

import pytesseract  # type: ignore[import-untyped]
from PIL import Image


class OcrEngine(Protocol):
    def extract_text(self, image_bytes: bytes) -> str: ...


class TesseractOcrEngine:
    def __init__(self, lang: str = "vie", timeout_seconds: float = 30.0) -> None:
        self._lang = lang
        self._timeout_seconds = timeout_seconds

    def extract_text(self, image_bytes: bytes) -> str:
        with Image.open(io.BytesIO(image_bytes)) as image:
            return str(
                pytesseract.image_to_string(
                    image,
                    lang=self._lang,
                    timeout=self._timeout_seconds,
                )
            ).strip()


def create_default_ocr_engine() -> TesseractOcrEngine | None:
    if shutil.which("tesseract") is None:
        return None
    return TesseractOcrEngine()
