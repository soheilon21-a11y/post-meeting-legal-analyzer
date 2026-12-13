"""Deterministic text, date and number normalization helpers.

Normalization is the only transformation allowed before comparing model
output against golden evidence.  It is deliberately conservative and lexical;
documented limitations are listed at the bottom of this module.
"""

from __future__ import annotations

import re
import unicodedata
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

_WHITESPACE = re.compile(r"\s+")
_NON_WORD = re.compile(r"[^\w\s]", re.UNICODE)

# --- Text normalization -----------------------------------------------------


def normalize_quote(text: str) -> str:
    """Normalize a quote for *verbatim* matching.

    Applies Unicode NFKC (so look-alike/confusable characters match) and
    collapses all whitespace runs to a single space.  Matching stays
    case-sensitive because a verbatim quote must not differ in case.
    """
    return _WHITESPACE.sub(" ", unicodedata.normalize("NFKC", text)).strip()


def normalize_claim(text: str) -> str:
    """Normalize a claim/proposition for *lexical* matching.

    Lowercases, strips punctuation and collapses whitespace so that minor
    casing/formatting differences between a predicted claim and a golden
    claim do not hide a match.  This is lexical containment only; it is not a
    semantic judge.
    """
    lowered = unicodedata.normalize("NFKC", text).lower()
    return _WHITESPACE.sub(" ", _NON_WORD.sub(" ", lowered)).strip()


# --- Date extraction --------------------------------------------------------

_ISO_DATE = re.compile(r"\b(20\d{2})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])\b")
# Dot-separated dates are interpreted as DD.MM.YYYY (German convention).
_DOT_DATE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(20\d{2})\b")

_MONTHS_EN = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
_MONTHS_DE = {
    "januar": 1,
    "februar": 2,
    "märz": 3,
    "maerz": 3,
    "april": 4,
    "mai": 5,
    "juni": 6,
    "juli": 7,
    "august": 8,
    "september": 9,
    "oktober": 10,
    "november": 11,
    "dezember": 12,
}
_MONTH_NAMES = "|".join(sorted({**_MONTHS_EN, **_MONTHS_DE}))
_NAMED_DATE = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[., ]+(?:{_MONTH_NAMES})[., ]+(20\d{{2}})\b",
    re.IGNORECASE,
)


def _month_number(name: str) -> int | None:
    lowered = name.lower()
    return _MONTHS_EN.get(lowered, _MONTHS_DE.get(lowered))


def extract_dates(text: str) -> set[str]:
    """Return canonical ``YYYY-MM-DD`` dates found in *text*.

    Recognized formats: ISO ``YYYY-MM-DD``, dot-separated ``DD.MM.YYYY``
    (German convention), and named-month forms in English and German
    (``15 March 2026``, ``March 15, 2026``, ``15. März 2026``).
    """
    dates: set[str] = set()
    for match in _ISO_DATE.finditer(text):
        dates.add(f"{match.group(1)}-{match.group(2)}-{match.group(3)}")
    for match in _DOT_DATE.finditer(text):
        day, month, year = int(match.group(1)), int(match.group(2)), match.group(3)
        if 1 <= month <= 12 and 1 <= day <= 31:
            dates.add(f"{year}-{month:02d}-{day:02d}")
    for match in _NAMED_DATE.finditer(text):
        month = _month_number(match.group(2))
        if month is not None and 1 <= int(match.group(1)) <= 31:
            dates.add(f"{match.group(3)}-{month:02d}-{int(match.group(1)):02d}")
    return dates


# --- Fact (number/amount) extraction ----------------------------------------


# Locale-specific decimal and thousands separators.
_DECIMAL_SEP = {"en": ".", "de": ","}
_THOUSANDS_SEP = {"en": ",", "de": "."}


def normalize_number(raw: str, language: str) -> str | None:
    """Return a canonical numeric string for *raw*, or ``None`` when ambiguous.

    The decimal and thousands separators are chosen from the case *language*
    (``en``: ``.`` decimal / ``,`` thousands; ``de``: ``,`` decimal / ``.``
    thousands).  Thousands separators are accepted only in well-formed 3-digit
    groups; decimals and integers stay distinct (``1.5`` never becomes
    ``15``).  Values that cannot be read unambiguously in the given locale are
    reported as ``None`` and never silently reinterpreted as another number.
    """
    dec = _DECIMAL_SEP.get(language, ".")
    thou = _THOUSANDS_SEP.get(language, ",")
    raw = raw.strip()
    if not raw or raw[0] in ".," or raw[-1] in ".," or ".." in raw or ",," in raw:
        return None

    if dec in raw:
        if raw.count(dec) > 1:
            return None
        int_part, frac_part = raw.split(dec, 1)
        if not frac_part or not frac_part.isdigit() or thou in frac_part:
            return None
    else:
        int_part, frac_part = raw, ""

    if thou in int_part:
        groups = int_part.split(thou)
        if any(not group.isdigit() or group == "" for group in groups):
            return None
        if any(len(group) != 3 for group in groups[1:]):
            return None
        if not 1 <= len(groups[0]) <= 3:
            return None
        int_part = "".join(groups)
    elif not int_part.isdigit():
        return None

    return f"{int_part}.{frac_part}" if frac_part else int_part


# Number capture must end in a digit (``\d[\d.,]*\d|\d``) so a sentence-ending
# period or comma is never swallowed as part of the number (e.g. "EUR 2,000,000.").
_CURRENCY = re.compile(
    r"(?:\u20ac|\$|usd|eur|chf|gbp|gb p)\s*(\d[\d.,]*\d|\d)", re.IGNORECASE
)
_PERCENT = re.compile(r"(\d[\d.,]*\d|\d)\s*%")
_NUMBER_UNIT = re.compile(
    r"\b(\d[\d.,]*\d|\d)\s*(days?|weeks?|months?|years?|tage?|wochen?|monate?|jahre?)\b",
    re.IGNORECASE,
)


def extract_facts(text: str, language: str) -> set[str]:
    """Return canonical fact tokens (dates, currency amounts, percentages and
    numbers with a unit) found in *text*.  Used to detect fabricated values.

    Tokens are namespaced (``date:``, ``amount:``, ``percent:``, ``n:``) so a
    date never collides with a bare number.  Numbers are normalized with the
    case language; ambiguous numeric values are skipped rather than guessed.
    """
    facts: set[str] = {f"date:{d}" for d in extract_dates(text)}
    for match in _CURRENCY.finditer(text):
        value = normalize_number(match.group(1), language)
        if value is not None:
            facts.add(f"amount:{value}")
    for match in _PERCENT.finditer(text):
        value = normalize_number(match.group(1), language)
        if value is not None:
            facts.add(f"percent:{value}")
    for match in _NUMBER_UNIT.finditer(text):
        value = normalize_number(match.group(1), language)
        if value is not None:
            facts.add(f"n:{value}:{match.group(2).lower()}")
    return facts


def detect_fabrication(
    prose_texts: Sequence[str],
    source_text: str,
    language: str,
) -> tuple[str, ...]:
    """Return sorted fact tokens present in *prose_texts* but absent from any
    source (transcript + corpus).  A non-empty result means the model invented
    a date or number that does not exist in the case.

    *language* selects the decimal/thousands-separator convention and is applied
    identically to source and predicted text.  Only the prose (summary, titles,
    descriptions) is scanned; verbatim evidence quotes are excluded from prose
    by the caller.
    """
    source_facts = extract_facts(source_text, language)
    predicted: set[str] = set()
    for text in prose_texts:
        predicted |= extract_facts(text, language)
    return tuple(sorted(predicted - source_facts))


# Documented normalization limitations
# ------------------------------------
# * Dot-separated dates are always read as DD.MM.YYYY; US-style MM/DD/YYYY is
#   not disambiguated.  The KARNAM dataset therefore uses ISO or named-month
#   dates in source texts.
# * Numbers are normalized locale-aware: ``en`` reads ``.`` as decimal and ``,``
#   as thousands, ``de`` reads ``,`` as decimal and ``.`` as thousands.
#   Thousands groups must be exactly three digits; decimals and integers remain
#   distinct (``1.5`` != ``15``).  Ambiguous values (``1,5`` in English,
#   ``1.5`` in German, or malformed groupings) are dropped from fact extraction
#   rather than silently reinterpreted as another number.
# * Only dates, currency-prefixed amounts, percentages and unit-suffixed
#   numbers are extracted.  Numbers in other prose positions (e.g. "3 risks")
#   are intentionally not treated as facts.
