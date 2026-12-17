from datetime import date

import pytest

from core.ingestion.normalization import (
    normalize_vietnamese_number,
    normalize_vietnamese_text,
    parse_vietnamese_date,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.200.000", 1200000),
        ("1.200.000 đ", 1200000),
        ("1200000", 1200000),
        (" 2.500.000 VNĐ ", 2500000),
        ("1.200.000,50", 1200000.5),
    ],
)
def test_normalize_vietnamese_number(raw: str, expected: int | float) -> None:
    assert normalize_vietnamese_number(raw) == expected


@pytest.mark.parametrize("raw", ["", "abc", "1.2.3.4x"])
def test_normalize_vietnamese_number_rejects_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_vietnamese_number(raw)


def test_parse_vietnamese_date_uses_day_first() -> None:
    assert parse_vietnamese_date("03/02/2026") == date(2026, 2, 3)
    assert parse_vietnamese_date("03-02-2026") == date(2026, 2, 3)
    assert parse_vietnamese_date("2026-02-03") == date(2026, 2, 3)


def test_parse_vietnamese_date_rejects_invalid_date() -> None:
    with pytest.raises(ValueError):
        parse_vietnamese_date("31/02/2026")


def test_normalize_vietnamese_text_converts_numbers_and_dates() -> None:
    text = "Giá 1.200.000 đ, ngày lập 03/02/2026; hạn 15-03-2026."

    normalized = normalize_vietnamese_text(text)

    assert "1200000 đ" in normalized
    assert "2026-02-03" in normalized
    assert "2026-03-15" in normalized
    assert "1.200.000" not in normalized
    assert "03/02/2026" not in normalized
