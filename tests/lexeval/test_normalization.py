"""Adversarial numeric-normalization tests.

These prove that locale-aware normalization keeps decimals distinct from
integers, handles thousands separators correctly, and never silently rewrites
an ambiguous value into another number.
"""

from __future__ import annotations

from lexeval.normalization import detect_fabrication
from lexeval.normalization import normalize_number

# --- decimal vs integer must stay distinct -----------------------------------


def test_english_decimal_is_distinct_from_integer() -> None:
    assert normalize_number("1.5", "en") == "1.5"
    assert normalize_number("15", "en") == "15"
    assert normalize_number("1.5", "en") != normalize_number("15", "en")


def test_german_decimal_is_distinct_from_integer() -> None:
    assert normalize_number("1,5", "de") == "1.5"
    assert normalize_number("15", "de") == "15"
    assert normalize_number("1,5", "de") != normalize_number("15", "de")


# --- thousands separators ----------------------------------------------------


def test_english_thousands_separator_normalizes() -> None:
    assert normalize_number("1,000", "en") == "1000"
    assert normalize_number("1,000,000", "en") == "1000000"
    assert normalize_number("12,345,678", "en") == "12345678"


def test_german_thousands_separator_normalizes() -> None:
    assert normalize_number("1.000", "de") == "1000"
    assert normalize_number("1.000.000", "de") == "1000000"
    assert normalize_number("12.345.678", "de") == "12345678"


def test_english_thousands_with_decimal_fraction() -> None:
    assert normalize_number("1,000.50", "en") == "1000.50"


def test_german_thousands_with_decimal_fraction() -> None:
    assert normalize_number("1.000,50", "de") == "1000.50"


# --- ambiguous values are never silently changed -----------------------------


def test_ambiguous_values_return_none() -> None:
    # Comma is a thousands separator in English, but "1,5" is not a valid group.
    assert normalize_number("1,5", "en") is None
    # Dot is a thousands separator in German, but "1.5" is not a valid group.
    assert normalize_number("1.5", "de") is None
    # Multiple decimal separators in the matching locale.
    assert normalize_number("1.2.3", "en") is None
    assert normalize_number("1,2,3", "de") is None
    # Invalid thousands grouping.
    assert normalize_number("1,00", "en") is None
    assert normalize_number("12,34", "en") is None
    assert normalize_number("1.00", "de") is None


def test_plain_integers_are_unchanged() -> None:
    assert normalize_number("12345", "en") == "12345"
    assert normalize_number("12345", "de") == "12345"


# --- fabrication integration -------------------------------------------------


def test_fabrication_distinguishes_decimal_from_integer() -> None:
    fabricated = detect_fabrication(["rate is 15%"], "rate is 1.5%", "en")
    assert "percent:15" in fabricated
    assert "percent:1.5" not in fabricated


def test_fabrication_german_decimal_matches_canonical_form() -> None:
    # Source and predicted use the same German decimal convention -> not fabricated.
    assert detect_fabrication(["Rate ist 1,5%"], "Rate ist 1,5%", "de") == ()
