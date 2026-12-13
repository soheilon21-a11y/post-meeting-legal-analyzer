"""Baseline save/load tests."""

from __future__ import annotations

import json

import pytest

from evals.karnam.baseline import load_baseline
from evals.karnam.baseline import save_baseline


def _summary() -> dict:
    return {
        "mode": "replay",
        "complete": True,
        "infra_error_count": 3,
        "dataset_hash": "hash-a",
        "config_signature": "sig-a",
        "structured_validity_rate": 0.8,
        "overall": {"recall_at_10": 0.07, "citation_correct_rate": 0.4},
    }


def test_save_and_load_roundtrip(tmp_path) -> None:
    path = tmp_path / "baseline.json"
    save_baseline(_summary(), baseline_id="b1", path=path)
    baseline = load_baseline(path)
    assert baseline["baseline_id"] == "b1"
    assert baseline["dataset_hash"] == "hash-a"
    assert baseline["infra_error_count"] == 3
    assert baseline["metrics"]["recall_at_10"] == pytest.approx(0.07)
    assert baseline["metrics"]["structured_validity_rate"] == pytest.approx(0.8)


def test_save_baseline_refuses_overwrite_without_force(tmp_path) -> None:
    path = tmp_path / "baseline.json"
    save_baseline(_summary(), baseline_id="b1", path=path)
    with pytest.raises(FileExistsError):
        save_baseline(_summary(), baseline_id="b2", path=path)


def test_save_baseline_force_overwrites(tmp_path) -> None:
    path = tmp_path / "baseline.json"
    save_baseline(_summary(), baseline_id="b1", path=path)
    save_baseline(_summary(), baseline_id="b2", path=path, force=True)
    assert load_baseline(path)["baseline_id"] == "b2"


def test_load_baseline_returns_none_when_missing(tmp_path) -> None:
    assert load_baseline(tmp_path / "nope.json") is None


def test_load_baseline_rejects_malformed(tmp_path) -> None:
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"no_metrics": True}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_baseline(path)
