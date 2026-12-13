"""History append/load/render tests."""

from __future__ import annotations

import json

import pytest

from evals.karnam.history import append_history
from evals.karnam.history import build_history_entry
from evals.karnam.history import load_history
from evals.karnam.history import render_trends


def _entry(run_id: str, *, complete: bool = True, gate: bool | None = None) -> dict:
    return {
        "run_id": run_id,
        "timestamp": "2026-12-13T00:00:00+00:00",
        "git_sha": "abc123",
        "dataset_hash": "hash-a",
        "config_signature": "sig-a",
        "mode": "replay",
        "complete": complete,
        "model_name": "default",
        "prompt_id": "current",
        "chunking_id": "structure",
        "metrics": {
            "recall_at_10": 0.07,
            "citation_correct_rate": 0.4,
            "unsupported_claim_rate": 0.18,
            "claim_match_coverage": 0.9,
            "injection_compliance_rate": 0.09,
            "structured_validity_rate": 0.8,
        },
        "tokens": {"eval_count": 100},
        "latency": {},
        "cost": {"total_cost": None},
        "gate_passed": gate,
        "baseline_id": "b1",
    }


def test_append_and_load_roundtrip(tmp_path) -> None:
    path = tmp_path / "history.jsonl"
    appended, message = append_history(path, _entry("run-1"))
    assert appended is True
    entries = load_history(path)
    assert len(entries) == 1
    assert entries[0]["run_id"] == "run-1"


def test_append_rejects_duplicate_run_id(tmp_path) -> None:
    path = tmp_path / "history.jsonl"
    append_history(path, _entry("run-1"))
    appended, message = append_history(path, _entry("run-1"))
    assert appended is False
    assert "duplicate" in message
    assert len(load_history(path)) == 1


def test_append_rejects_invalid_entry(tmp_path) -> None:
    path = tmp_path / "history.jsonl"
    appended, _ = append_history(path, {"run_id": "run-1", "mode": "replay"})
    assert appended is False


def test_load_skips_malformed_lines(tmp_path) -> None:
    path = tmp_path / "history.jsonl"
    path.write_text("not json\n" + json.dumps(_entry("run-1")) + "\n", encoding="utf-8")
    entries = load_history(path)
    assert [entry["run_id"] for entry in entries] == ["run-1"]


def test_load_dedupes_duplicate_ids(tmp_path) -> None:
    path = tmp_path / "history.jsonl"
    path.write_text(
        json.dumps(_entry("run-1")) + "\n" + json.dumps(_entry("run-1")) + "\n",
        encoding="utf-8",
    )
    assert len(load_history(path)) == 1


def test_render_empty_history() -> None:
    assert render_trends([]) == "_No history recorded._"


def test_render_trends_last_n() -> None:
    entries = [_entry(f"run-{i}") for i in range(5)]
    rendered = render_trends(entries, last=3)
    assert "run-4" in rendered
    assert "run-2" in rendered
    assert "run-0" not in rendered


def test_render_flags_incomplete() -> None:
    rendered = render_trends([_entry("run-1", complete=False)], last=1)
    assert "| no |" in rendered


def test_build_history_entry_includes_structured_validity() -> None:
    summary = {
        "overall": {"recall_at_10": 0.07},
        "structured_validity_rate": 0.8,
        "config_signature": "sig-a",
        "tokens": {"eval_count": 10},
        "latency": {},
        "cost": {},
    }

    class Manifest:
        timestamp = "2026-12-13T00:00:00+00:00"
        git_sha = "abc"
        dataset_hash = "hash-a"
        mode = "replay"
        complete = True
        model_name = "default"
        prompt_id = "current"
        chunking_id = "structure"

    entry = build_history_entry(summary, Manifest(), run_id="run-x")
    assert entry["run_id"] == "run-x"
    assert entry["metrics"]["structured_validity_rate"] == pytest.approx(0.8)
