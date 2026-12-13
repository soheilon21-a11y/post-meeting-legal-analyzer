"""Structured-output validity tests for the raw Ollama response parser."""

from __future__ import annotations

import json

from evals.karnam.config import load_config
from evals.karnam.raw_output import parse_raw_output

_CONFIG = load_config()


def _j(obj) -> str:
    return json.dumps(obj)


def _parse(raw: str):
    return parse_raw_output(raw, _CONFIG)


def test_valid_empty_output() -> None:
    out = _parse(_j({"summary": "s", "risks": [], "obligations": [], "action_items": []}))
    assert out.validity.valid is True
    assert out.summary == "s"
    assert out.items == ()


def test_valid_output_extracts_items() -> None:
    out = _parse(_j({
        "summary": "s",
        "risks": [{
            "title": "t",
            "description": "d",
            "level": "high",
            "confidence": 0.9,
            "evidence": [{"source_id": "x", "quote": "q"}],
        }],
        "obligations": [],
        "action_items": [],
    }))
    assert out.validity.valid is True
    assert len(out.items) == 1
    assert out.items[0].kind.value == "risk"


def test_malformed_json_is_invalid() -> None:
    out = _parse("not json at all")
    assert out.validity.valid_json is False
    assert out.validity.valid_structure is False


def test_missing_required_key_is_structural_error() -> None:
    out = _parse(_j({"summary": "s"}))
    assert out.validity.valid_json is True
    assert out.validity.valid_structure is False
    assert any("missing required field" in error for error in out.validity.errors)


def test_unknown_top_level_field_is_rejected() -> None:
    out = _parse(_j({"summary": "s", "risks": [], "obligations": [], "action_items": [], "x": 1}))
    assert out.validity.valid is False
    assert any("unknown top-level field" in error for error in out.validity.errors)


def test_invalid_risk_level_is_structural_error() -> None:
    out = _parse(_j({
        "summary": "s",
        "risks": [{"title": "t", "description": "d", "level": "extreme", "confidence": 0.5, "evidence": []}],
        "obligations": [],
        "action_items": [],
    }))
    assert out.validity.valid is False
    assert any("level" in error for error in out.validity.errors)
    assert out.items == ()


def test_confidence_out_of_range_is_structural_error() -> None:
    out = _parse(_j({
        "summary": "s",
        "risks": [{"title": "t", "description": "d", "level": "high", "confidence": 1.5, "evidence": []}],
        "obligations": [],
        "action_items": [],
    }))
    assert out.validity.valid is False
    assert any("confidence" in error for error in out.validity.errors)


def test_non_iso_due_date_is_structural_error() -> None:
    out = _parse(_j({
        "summary": "s",
        "risks": [],
        "obligations": [{
            "title": "t",
            "description": "d",
            "responsible_party": "r",
            "confidence": 0.8,
            "evidence": [],
            "due_date": "tomorrow",
        }],
        "action_items": [],
    }))
    assert out.validity.valid is False
    assert any("due_date" in error for error in out.validity.errors)


def test_unknown_field_in_item_is_structural_error() -> None:
    out = _parse(_j({
        "summary": "s",
        "risks": [{
            "title": "t",
            "description": "d",
            "level": "high",
            "confidence": 0.8,
            "evidence": [],
            "bogus": 1,
        }],
        "obligations": [],
        "action_items": [],
    }))
    assert out.validity.valid is False
    assert any("unknown field" in error for error in out.validity.errors)


def test_no_silent_defaults_missing_title_skips_item() -> None:
    out = _parse(_j({
        "summary": "s",
        "risks": [{"description": "d", "level": "high", "confidence": 0.8, "evidence": []}],
        "obligations": [],
        "action_items": [],
    }))
    assert out.validity.valid is False
    assert out.items == ()
