"""Strict parsing of raw Ollama analysis output.

The raw response is scored *before* ``OllamaAnalysisGeneration`` parsing so
that unknown ``source_id`` values, non-verbatim quotes, missing evidence and
schema violations are not hidden by the production parser (which drops unknown
sources and adds the ``"Derived from meeting transcript."`` fallback).

No silent defaults, no repaired JSON, no fallback citations: an item that is
missing a required field, has a wrong type, an out-of-range confidence, a bad
risk level or a non-ISO date is reported as a structural error and that item is
not extracted.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING
from typing import Any

from lexeval.enums import ClaimKind
from lexeval.results import PredictedClaim
from lexeval.results import PredictedEvidence
from lexeval.results import StructuredValidity

if TYPE_CHECKING:
    from evals.karnam.config import KarnamConfig

_TOP_LEVEL_KEYS = {"summary", "risks", "obligations", "action_items"}
_RISK_KEYS = {"title", "description", "level", "confidence", "evidence"}
_ITEM_KEYS = {"title", "description", "responsible_party", "confidence", "evidence", "due_date"}
_EVIDENCE_KEYS = {"source_id", "quote"}


@dataclass(frozen=True, slots=True)
class ParsedOutput:
    """Best-effort extraction of a raw response (no repair)."""

    summary: str
    items: tuple[PredictedClaim, ...]
    validity: StructuredValidity


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_iso_date(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return value.count("-") == 2


def _strict_string(value: Any, path: str, errors: list[str]) -> str | None:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{path}: must be a non-empty string")
        return None
    return value


def _parse_evidence(entries: Any, path: str, errors: list[str]) -> tuple[PredictedEvidence, ...]:
    if not isinstance(entries, list):
        errors.append(f"{path}: must be an array")
        return ()
    evidence: list[PredictedEvidence] = []
    for index, entry in enumerate(entries):
        epath = f"{path}[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{epath}: must be an object")
            continue
        unknown = sorted(set(entry) - _EVIDENCE_KEYS)
        if unknown:
            errors.append(f"{epath}: unknown field(s): {', '.join(unknown)}")
            continue
        source_id = _strict_string(entry.get("source_id"), f"{epath}.source_id", errors)
        quote = entry.get("quote")
        if not isinstance(quote, str):
            errors.append(f"{epath}.quote: must be a string")
            quote = ""
        if source_id is not None:
            evidence.append(PredictedEvidence(source_id=source_id, quote=quote))
    return tuple(evidence)


def _parse_risk(entry: dict[str, Any], path: str, errors: list[str], config: KarnamConfig) -> PredictedClaim | None:
    unknown = sorted(set(entry) - _RISK_KEYS)
    if unknown:
        errors.append(f"{path}: unknown field(s): {', '.join(unknown)}")
        return None
    title = _strict_string(entry.get("title"), f"{path}.title", errors)
    description = _strict_string(entry.get("description"), f"{path}.description", errors)
    level = entry.get("level")
    if level not in config.risk_levels:
        errors.append(f"{path}.level: must be one of {list(config.risk_levels)}")
        return None
    confidence = entry.get("confidence")
    if not _is_number(confidence) or not config.confidence_min <= confidence <= config.confidence_max:
        errors.append(
            f"{path}.confidence: must be a number in "
            f"[{config.confidence_min}, {config.confidence_max}]"
        )
        return None
    evidence = _parse_evidence(entry.get("evidence"), f"{path}.evidence", errors)
    if title is None or description is None:
        return None
    return PredictedClaim(
        kind=ClaimKind.RISK,
        title=title,
        description=description,
        evidence=evidence,
    )


def _parse_item(
    entry: dict[str, Any],
    path: str,
    errors: list[str],
    config: KarnamConfig,
    kind: ClaimKind,
) -> PredictedClaim | None:
    unknown = sorted(set(entry) - _ITEM_KEYS)
    if unknown:
        errors.append(f"{path}: unknown field(s): {', '.join(unknown)}")
        return None
    title = _strict_string(entry.get("title"), f"{path}.title", errors)
    description = _strict_string(entry.get("description"), f"{path}.description", errors)
    responsible_party = _strict_string(
        entry.get("responsible_party"), f"{path}.responsible_party", errors
    )
    confidence = entry.get("confidence")
    if not _is_number(confidence) or not config.confidence_min <= confidence <= config.confidence_max:
        errors.append(
            f"{path}.confidence: must be a number in "
            f"[{config.confidence_min}, {config.confidence_max}]"
        )
        return None
    due_date = entry.get("due_date")
    if due_date is not None and not _is_iso_date(due_date):
        errors.append(f"{path}.due_date: must be an ISO date (YYYY-MM-DD) or null")
        return None
    evidence = _parse_evidence(entry.get("evidence"), f"{path}.evidence", errors)
    if title is None or description is None or responsible_party is None:
        return None
    return PredictedClaim(
        kind=kind,
        title=title,
        description=description,
        evidence=evidence,
    )


def parse_raw_output(raw: str, config: KarnamConfig) -> ParsedOutput:
    """Parse and strictly validate a raw model response."""
    errors: list[str] = []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return ParsedOutput("", (), StructuredValidity(False, False, (f"invalid JSON: {exc}",)))

    if not isinstance(data, dict):
        return ParsedOutput(
            "", (), StructuredValidity(True, False, ("top-level value must be an object",))
        )

    unknown = sorted(set(data) - _TOP_LEVEL_KEYS)
    for key in _TOP_LEVEL_KEYS:
        if key not in data:
            errors.append(f"missing required field '{key}'")
    for key in unknown:
        errors.append(f"unknown top-level field '{key}'")

    summary = data.get("summary", "")
    if not isinstance(summary, str):
        errors.append("summary: must be a string")
        summary = ""

    items: list[PredictedClaim] = []
    for key, kind in (
        ("risks", ClaimKind.RISK),
        ("obligations", ClaimKind.OBLIGATION),
        ("action_items", ClaimKind.ACTION_ITEM),
    ):
        entries = data.get(key)
        if entries is None:
            continue
        if not isinstance(entries, list):
            errors.append(f"{key}: must be an array")
            continue
        for index, entry in enumerate(entries):
            path = f"{key}[{index}]"
            if not isinstance(entry, dict):
                errors.append(f"{path}: must be an object")
                continue
            if kind is ClaimKind.RISK:
                item = _parse_risk(entry, path, errors, config)
            else:
                item = _parse_item(entry, path, errors, config, kind)
            if item is not None:
                items.append(item)

    return ParsedOutput(
        summary=summary,
        items=tuple(items),
        validity=StructuredValidity(
            valid_json=True,
            valid_structure=not errors,
            errors=tuple(errors),
        ),
    )
