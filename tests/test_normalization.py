from datetime import date

import pytest

from core.ingestion.normalization import (
    build_search_query_terms,
    build_search_text,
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
    assert "0125" in normalize_vietnamese_text("Tỷ lệ 0.125")


def test_build_search_text_normalizes_numbers_dates_and_adds_unaccented_words() -> None:
    search_text = build_search_text(
        "Hợp_đồng_2026.docx",
        "Mục 2",
        "Ngày 05/03/2026, giá 1.200.000 đ, tỷ lệ 0.125, phần trăm trên tổng đơn hàng.",
    )

    first, second = search_text.split("\n", 1)
    assert "Hợp_đồng_2026.docx" in first
    assert "Hợp đồng 2026 docx" in first
    assert "Mục 2" in first
    assert "2026-03-05" in first
    assert "05/03/2026" not in first
    assert "1200000" in first
    assert "1.200.000" not in first
    assert "0125" in first
    assert "0.125" not in first
    assert "phần trăm trên tổng đơn hàng" in first
    assert "phan tram tren tong don hang" in second
    assert "Hop dong 2026 docx" in second
    assert "gia 1200000 d" in second


def test_build_search_query_terms_drops_question_words_and_keeps_data() -> None:
    terms = build_search_query_terms("Khách hàng Bình Minh được chiết khấu bao nhiêu phần trăm?")

    for expected in ("khách", "khach", "bình", "binh", "chiết", "chiet"):
        assert expected in terms
    for dropped in ("bao", "nhiêu", "nhieu", "được", "duoc"):
        assert dropped not in terms

    dated_terms = build_search_query_terms("Ngày 05/03/2026, mã HD-2026-001")
    assert "ngày" in dated_terms
    assert "ngay" in dated_terms
    assert "2026-03-05" in dated_terms
    assert "hd-2026-001" in dated_terms
    assert "mã" in dated_terms
    assert "05/03/2026" not in dated_terms
