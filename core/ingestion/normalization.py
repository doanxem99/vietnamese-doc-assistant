from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

DateValue = date | datetime
NumberMode = Literal["vi", "en"]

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


def decode_csv_bytes(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1258")
    return unicodedata.normalize("NFC", text)


def clean_number_text(value: str) -> str:
    text = value.replace("\u00a0", " ").strip()
    text = re.sub(r"(?i)vnd", "", text)
    text = text.replace("đ", "").replace("Đ", "")
    text = re.sub(r"(?i)\s+d$", "", text)
    return text.replace(" ", "")


def parse_number_in_mode(value: str, mode: NumberMode) -> int | float | None:
    text = clean_number_text(value)
    if not text:
        return None
    sign = 1
    if text[0] in "+-":
        sign = -1 if text[0] == "-" else 1
        text = text[1:]
    if not text:
        return None
    decimal_sep = "," if mode == "vi" else "."
    group_sep = "." if mode == "vi" else ","
    try:
        if decimal_sep in text:
            if text.count(decimal_sep) != 1:
                return None
            int_part, frac = text.split(decimal_sep, 1)
            if not frac.isdigit():
                return None
            if group_sep in int_part:
                groups = int_part.split(group_sep)
                if (
                    not 1 <= len(groups[0]) <= 3
                    or groups[0].startswith("0")
                    or any(len(group) != 3 or not group.isdigit() for group in groups[1:])
                ):
                    return None
                digits = "".join(groups)
            else:
                if not int_part.isdigit():
                    return None
                if len(int_part) > 1 and int_part.startswith("0"):
                    return None
                digits = int_part
            number = Decimal(digits + "." + frac)
        else:
            if group_sep in text:
                groups = text.split(group_sep)
                if (
                    not 1 <= len(groups[0]) <= 3
                    or groups[0].startswith("0")
                    or any(len(group) != 3 or not group.isdigit() for group in groups[1:])
                ):
                    return None
                digits = "".join(groups)
            else:
                if not text.isdigit():
                    return None
                digits = text
            number = Decimal(digits)
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    if sign < 0:
        number = -number
    if number == number.to_integral_value():
        return int(number)
    return float(number)


def parse_date_time(text: str) -> DateValue | None:
    match = re.fullmatch(
        r"(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?",
        text.strip(),
    )
    if match is None:
        match = re.fullmatch(
            r"(\d{1,2})-(\d{1,2})-(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?",
            text.strip(),
        )
    if match is not None:
        day, month, year, hour, minute, second = match.groups()
        try:
            if hour is None:
                return date(int(year), int(month), int(day))
            return datetime(
                int(year),
                int(month),
                int(day),
                int(hour),
                int(minute),
                int(second or 0),
            )
        except ValueError:
            return None
    match = re.fullmatch(
        r"(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?",
        text.strip(),
    )
    if match is None:
        return None
    year, month, day, hour, minute, second = match.groups()
    try:
        if hour is None:
            return date(int(year), int(month), int(day))
        return datetime(
            int(year),
            int(month),
            int(day),
            int(hour),
            int(minute),
            int(second or 0),
        )
    except ValueError:
        return None
