from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

_NUMBER_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{3})+)(?![\d.])")
_DATE_SLASH_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_DATE_DASH_RE = re.compile(r"\b(\d{1,2})-(\d{1,2})-(\d{4})\b")


def normalize_vietnamese_number(value: str) -> int | float:
    text = value.strip()
    for token in ("VNĐ", "VND", "vnđ", "vnd", "đ", "Đ"):
        text = text.replace(token, "")
    text = text.replace(" ", "").replace("\u00a0", "")
    if not text:
        raise ValueError(f"Invalid Vietnamese number: {value!r}")

    if "," in text:
        text = text.replace(".", "").replace(",", ".") if "." in text else text.replace(",", ".")
    else:
        text = text.replace(".", "")

    try:
        number = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid Vietnamese number: {value!r}") from exc
    if not number.is_finite():
        raise ValueError(f"Invalid Vietnamese number: {value!r}")
    if number == number.to_integral_value():
        return int(number)
    return float(number)


def parse_vietnamese_date(value: str) -> date:
    text = value.strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Invalid Vietnamese date: {value!r}")


def _normalize_date_match(match: re.Match[str]) -> str:
    day = int(match.group(1))
    month = int(match.group(2))
    year = int(match.group(3))
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return match.group(0)


def normalize_vietnamese_text(text: str) -> str:
    normalized = _NUMBER_RE.sub(lambda match: match.group(1).replace(".", ""), text)
    normalized = _DATE_SLASH_RE.sub(_normalize_date_match, normalized)
    return _DATE_DASH_RE.sub(_normalize_date_match, normalized)
